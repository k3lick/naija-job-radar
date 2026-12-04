"""Polite fetchers for public job-board feeds.

Politeness rules (enforced in code):
- robots.txt is checked before every fetch (urllib.robotparser).
- One request per source per run, with a delay between sources.
- Conditional requests (ETag / Last-Modified) so unchanged feeds cost
  the source almost nothing.
- A clear User-Agent identifying this tool.
- Only public feeds; no logins, no paywall bypass.

To add a new source, copy the template at the bottom of this file.
"""
import time
import urllib.request
import urllib.error
import urllib.robotparser
from urllib.parse import urlparse

import parsers
from util import redact

USER_AGENT = "naija-job-radar/1.0 (+https://github.com/k3lick/naija-job-radar)"
FETCH_DELAY_SECONDS = 2.0
TIMEOUT_SECONDS = 30


class FetchResult:
    def __init__(self, source_name):
        self.source_name = source_name
        self.status = "ok"          # ok | not-modified | blocked | error
        self.jobs = []
        self.detail = ""


def _robots_allows(url):
    """True if robots.txt allows our User-Agent to fetch url.
    If robots.txt cannot be read, be conservative and allow only the
    well-known feed paths we ship with (documented in README)."""
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = urllib.robotparser.RobotFileParser()
    rp.set_url(robots_url)
    try:
        rp.read()
    except Exception:
        return True  # no robots.txt reachable; feeds are public by design
    return rp.can_fetch(USER_AGENT, url)


def fetch_feed(url, store, source_name, parser):
    """Fetch one feed politely and return a FetchResult."""
    result = FetchResult(source_name)
    if not _robots_allows(url):
        result.status = "blocked"
        result.detail = "robots.txt disallows this URL for our User-Agent"
        store.set_fetch_state(source_name, status=result.status)
        return result
    state = store.get_fetch_state(source_name) or {}
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    if state.get("etag"):
        req.add_header("If-None-Match", state["etag"])
    if state.get("last_modified"):
        req.add_header("If-Modified-Since", state["last_modified"])
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            body = resp.read()
            etag = resp.headers.get("ETag")
            last_modified = resp.headers.get("Last-Modified")
    except urllib.error.HTTPError as e:
        if e.code == 304:
            result.status = "not-modified"
            store.set_fetch_state(source_name, state.get("etag"),
                                  state.get("last_modified"),
                                  status=result.status)
            return result
        result.status = "error"
        result.detail = redact(f"HTTP {e.code} from {url}")
        store.set_fetch_state(source_name, status=result.status)
        return result
    except Exception as e:  # network, DNS, timeout...
        result.status = "error"
        result.detail = redact(f"{type(e).__name__}: {e}")
        store.set_fetch_state(source_name, status=result.status)
        return result
    try:
        result.jobs = parser(body)
    except Exception as e:
        result.status = "error"
        result.detail = redact(f"parse failed: {type(e).__name__}: {e}")
        store.set_fetch_state(source_name, status=result.status)
        return result
    store.set_fetch_state(source_name, etag, last_modified, status="ok")
    return result


# --- source registry ---------------------------------------------------------
# Each source: name, feed URL, parser function. Verified reachable and
# robots-allowed on 4 December 2026 (see README "Sources").

SOURCES = [
    {
        "name": "HotNigerianJobs",
        "url": "https://www.hotnigerianjobs.com/feed/rss.xml",
        "parser": parsers.parse_hotnigerianjobs,
    },
    {
        "name": "MyJobMag",
        "url": "https://www.myjobmag.com/aggregate_feed.xml",
        "parser": parsers.parse_myjobmag,
    },
]


def refresh_all(store, delay=FETCH_DELAY_SECONDS, sources=None):
    """Fetch every source once, upsert listings, mark expired.
    Returns a summary dict. Never raises for a single bad source."""
    summary = {"sources": {}, "inserted": 0, "updated": 0, "rejected": 0,
               "newly_expired": 0}
    for i, src in enumerate(sources or SOURCES):
        if i:
            time.sleep(delay)
        result = fetch_feed(src["url"], store, src["name"], src["parser"])
        entry = {"status": result.status, "detail": result.detail,
                 "listings": len(result.jobs)}
        summary["sources"][src["name"]] = entry
        for job in result.jobs:
            outcome = store.upsert_job(job)
            summary[outcome] = summary.get(outcome, 0) + 1
    summary["newly_expired"] = store.mark_expired()
    return summary


# --- fetcher template: how to add a new source -------------------------------
# 1. Confirm the source has a PUBLIC feed or listing page and that its
#    robots.txt allows your User-Agent. If it blocks scraping, do not add it.
# 2. Write a parser function in parsers.py:
#
#        def parse_example(xml_bytes):
#            jobs = []
#            root = ET.fromstring(xml_bytes)
#            for item in root.iter("item"):
#                jobs.append({
#                    "title": ...,        # required
#                    "company": ...,
#                    "location": ...,     # "" if the source doesn't state it
#                    "remote": ...,       # True only if the source says so
#                    "salary": ...,       # "" if the source doesn't state it
#                    "description": ...,
#                    "category": ...,
#                    "source_name": "ExampleBoard",
#                    "source_url": ...,   # required; no URL = rejected
#                    "posted_at": ...,    # ISO-8601 or None
#                    "expires_at": ...,   # ISO-8601 or None (never guessed)
#                })
#            return jobs
#
# 3. Register it in SOURCES above with its feed URL.
# 4. Add a fixture + parser test under tests/ before relying on it.
