# Naija Job Radar

Aggregates **public** Nigerian job listings into one searchable board with
the filters job seekers actually need — role keyword, remote, location,
salary shown, new today. Every listing keeps its source URL and links back
to the original posting.

**Honesty rules (enforced in code, not just promised):**

- No listing is ever stored without a source URL.
- Salary, deadline and location are shown **only when the source states
  them**. If a source doesn't state a salary, the field stays empty —
  nothing is estimated or invented.
- Expired listings are **marked, never silently deleted**.
- Optional AI CV-match scoring never fabricates a score: without an API
  key or without your CV text, it returns an honest error.

Backend is Python standard library only (`urllib` + `sqlite3` +
`xml.etree`) — zero installs, runs in Termux. Frontend is vanilla
HTML/CSS/JS, mobile-first, no build step. Ships with an **empty database**;
run the fetcher once to fill it. (The sample listings under
`tests/fixtures/` are hand-made test data, never presented as real jobs.)

## Live service

**<https://naija-job-radar.100kelick.workers.dev>** — the live board,
running as a Cloudflare Worker, so anyone can browse listings in a
browser without installing anything. It serves the same search UI
and API as the local version, stores listings in Cloudflare KV (one blob
per source), and refreshes from the same two public feeds every 6 hours
via a cron trigger — plus on demand via the "Refresh listings" button.
The same honesty rules and coverage limits apply (see "Honest limits"
below): only public feeds from HotNigerianJobs and MyJobMag, every
listing keeps its source URL, salary/deadline shown only when the source
states them, expired listings marked not deleted. Two notes about the
live service: listings can lag up to a minute behind a refresh (KV is
eventually consistent), and AI CV-match is **not** configured on the
live service — it returns an honest error instead of a score. Run the
local version below for CV-match and full control of your own database.

## Quick start

1. Install it (see your platform below).
2. Start it: `bash install.sh` (Termux/Linux/macOS) or `.\install.ps1`
   (Windows).
3. Open <http://127.0.0.1:8080> and click **Refresh listings** — or run
   `python3 fetch.py` in the folder.

## Install

### Termux (Android)

```bash
pkg update -y && pkg install -y git python
git clone https://github.com/k3lick/naija-job-radar.git
cd naija-job-radar
bash install.sh
```

Stop it later with `bash stop.sh`. Tip: run `termux-wake-lock` first so
Android doesn't kill Termux in the background.

### Linux (bash)

```bash
git clone https://github.com/k3lick/naija-job-radar.git
cd naija-job-radar
bash install.sh
```

If Python 3 is missing, the script installs it via apt-get.
`bash install.sh --foreground` runs it in the terminal instead.

### macOS

```bash
git clone https://github.com/k3lick/naija-job-radar.git
cd naija-job-radar
bash install.sh
```

If Python 3 is missing, the script installs it via Homebrew (or run
`xcode-select --install` first). `bash install.sh --foreground` runs it in
the terminal instead.

### Windows (PowerShell)

```powershell
git clone https://github.com/k3lick/naija-job-radar.git
cd naija-job-radar
.\install.ps1
```

Stop with `.\install.ps1 -Stop` or `.\stop.ps1`. If PowerShell complains
about script execution policy, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.
(Python 3 must be on your PATH. The PowerShell scripts were syntax-reviewed
but not executed on the build machine, which has no PowerShell.)

## Using it

- **Search**: role keyword + location boxes, plus filter chips — Remote,
  Lagos, Salary shown, New today, Show expired.
- **Saved searches** are stored in your browser's localStorage (this device
  only, no account).
- **Refresh listings** fetches every source once, politely (see below).
  You can also run `python3 fetch.py` from a terminal or a cron job.
- Every card links out to the original posting on the source site. Apply
  there, not here — this board never collects applications.

### API

| Endpoint | What it does |
|---|---|
| `GET /healthz` | `{"status":"ok", "total":…, "active":…, "expired":…}` |
| `GET /jobs` | Listings. Filters: `role`, `remote=1`, `location`, `salary_known=1`, `include_expired=1`, `limit`, `offset` |
| `GET /jobs/new-today` | Listings posted today (server's local date) |
| `POST /api/refresh` | Fetch all sources once |
| `POST /api/cv-match` | Optional AI CV scoring: `{"job_id":…, "cv_text":…}` |

### Optional CV-match (AI)

Off by default. To enable, put a key in `.env` (any OpenAI-compatible
provider):

```
OPENAI_API_KEY=...
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o-mini
```

Then paste your CV text in the UI and use "Score my CV" on a card. Without
a key **or** without CV text you get an honest error — the tool never
invents a score. Keys live only in `.env` (git-ignored), are never printed,
and are redacted from logs and errors.

## Sources

Verified reachable, robots-allowed and parseable on 4 December 2026:

| Source | Feed | Notes |
|---|---|---|
| HotNigerianJobs | `https://www.hotnigerianjobs.com/feed/rss.xml` | RSS. Location/salary extracted only when the description states them ("located in X", "Salary: …"). No deadline in feed. |
| MyJobMag | `https://www.myjobmag.com/aggregate_feed.xml` | RSS with structured fields (position, company, location, salary, expiryDate). Salary field exists but is usually empty — shown only when populated. |

**Dropped, honestly:**

- **Jobberman** — its robots.txt disallows job detail pages (`/job/`) and
  every query-filtered listing URL, and its listing pages are JS-driven.
  Not usable politely, so it is not included.
- **NgCareers** — no robots.txt and no public feed verified; not included
  rather than scraped blind.

### Politeness rules

- robots.txt is checked before every fetch; a disallowed URL is skipped.
- One request per source per refresh, with a delay between sources.
- Conditional requests (ETag / Last-Modified) so unchanged feeds cost the
  source almost nothing.
- A clear User-Agent identifies this tool. Public feeds only — no logins,
  no paywall bypass.

### How to add a new source (fetcher template)

1. Confirm the source has a **public** feed or listing page and that its
   robots.txt allows your User-Agent. If it blocks scraping, do not add it.
2. Write a parser in `parsers.py` returning dicts with: `title`, `company`,
   `location` (`""` if unstated), `remote` (True only if the source says
   so), `salary` (`""` if unstated), `description`, `category`,
   `source_name`, `source_url` (required — no URL means the listing is
   rejected), `posted_at`, `expires_at` (ISO-8601 or `None`, never
   guessed). A commented template sits at the bottom of `fetchers.py`.
3. Register it in `SOURCES` in `fetchers.py` with its feed URL.
4. Add a fixture + parser test under `tests/` before relying on it.

## Configuration

`.env` (created from `.env.example` on first run; real environment
variables win):

| Variable | Default | Meaning |
|---|---|---|
| `HOST` | `127.0.0.1` | Bind address (localhost only by design) |
| `PORT` | `8080` | Port |
| `DB_PATH` | `jobs.db` | SQLite file |
| `STALE_DAYS` | `60` | Listings older than this (with no source deadline) get a "may be closed" hint — a display hint only, never deleted |
| `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL` | unset | Optional CV-match |

## Honest limits

- **Coverage is partial by design.** Only public feeds from two boards are
  mirrored; many Nigerian jobs are posted elsewhere (company sites,
  LinkedIn, WhatsApp groups) and will never appear here.
- Feeds are general job feeds, not tech-only — use the role keyword filter
  (e.g. "developer", "data", "support") to narrow down.
- "Remote" is set only when the source's title or location says so; a job
  that is remote in practice but doesn't say so won't match the Remote
  filter.
- Salary extraction from HotNigerianJobs copies the source's own
  "Salary: …" sentence verbatim; if a posting states salary in other
  words, it won't be picked up. MyJobMag's salary field is usually empty.
- Expiry marking uses the source-stated deadline where one exists
  (MyJobMag). HotNigerianJobs states no deadline, so those listings are
  only flagged "stale" after `STALE_DAYS` — they may already be closed.
- No accounts, no application tracking, no email alerts. Browsing only.
- `install.ps1` / `stop.ps1` are syntax-reviewed but not executed (no
  PowerShell on the build machine).

## Tests

```bash
python3 -m unittest discover -s tests
```

14 tests: fetcher parsing against fixture RSS (both sources), dedupe by
URL, no listing without a source URL, filter logic (role / remote /
location / salary-known), expired marking, new-today, and CV-match honest
errors (no key / no CV text).

## Files

| File | Purpose |
|---|---|
| `server.py` | HTTP server + REST API + static UI |
| `fetch.py` | CLI: fetch all sources once |
| `fetchers.py` | Polite fetcher (robots, delays, conditional requests) + source registry + template |
| `parsers.py` | RSS parsers for HotNigerianJobs and MyJobMag |
| `db.py` | SQLite store (dedupe by URL, expired marking, filters) |
| `cv_match.py` | Optional AI CV scoring (honest errors, never fabricates) |
| `util.py` | .env loading + secret redaction |
| `web/` | Search UI (index.html, app.js, style.css) |
| `tests/` | Unit tests + hand-made fixture feeds (test data only) |
| `install.sh` / `stop.sh` | Termux / Linux / macOS install + stop |
| `install.ps1` / `stop.ps1` | Windows PowerShell install + stop |

## Licence

MIT — see [LICENSE](LICENSE).
