"use strict";

const state = {
  role: "", location: "", remote: false, salaryKnown: false,
  newToday: false, includeExpired: false, offset: 0, limit: 30, total: 0,
};

const $ = (id) => document.getElementById(id);

function setStatus(msg) { $("status").textContent = msg; }

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function fmtDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d) ? "" : d.toLocaleDateString("en-GB",
    { day: "numeric", month: "short", year: "numeric" });
}

function card(job) {
  const badges = [];
  if (job.remote) badges.push('<span class="badge remote">Remote</span>');
  if (job.salary) badges.push('<span class="badge salary">Salary: ' + esc(job.salary) + "</span>");
  if (job.expired) badges.push('<span class="badge expired">Expired (source deadline passed)</span>');
  else if (job.stale) badges.push('<span class="badge stale">Old listing — may be closed</span>');
  const posted = fmtDate(job.posted_at);
  const deadline = job.expires_at
    ? '<div class="meta">Deadline: ' + esc(fmtDate(job.expires_at)) + "</div>" : "";
  return `
  <article class="card">
    <h3><a href="${esc(job.source_url)}" target="_blank" rel="noopener">${esc(job.title)}</a></h3>
    <div class="meta">${esc(job.company)}${job.location ? " · " + esc(job.location) : ""}${posted ? " · Posted " + esc(posted) : ""}</div>
    <div class="badges">${badges.join(" ")}</div>
    <p class="desc">${esc(job.description)}</p>
    ${deadline}
    <div class="card-actions">
      <a class="apply" href="${esc(job.source_url)}" target="_blank" rel="noopener">View on ${esc(job.source_name)} ↗</a>
      <button class="score" data-job-id="${job.id}">Score my CV</button>
    </div>
  </article>`;
}

async function load(reset) {
  if (reset) { state.offset = 0; $("results").innerHTML = ""; }
  const params = new URLSearchParams();
  let url;
  if (state.newToday) {
    url = "/jobs/new-today";
    params.set("limit", state.limit);
  } else {
    url = "/jobs";
    if (state.role) params.set("role", state.role);
    if (state.location) params.set("location", state.location);
    if (state.remote) params.set("remote", "1");
    if (state.salaryKnown) params.set("salary_known", "1");
    params.set("limit", state.limit);
    params.set("offset", state.offset);
  }
  if (state.includeExpired) params.set("include_expired", "1");
  setStatus("Loading…");
  try {
    const res = await fetch(url + "?" + params.toString());
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
    state.total = data.total;
    const html = data.jobs.map(card).join("");
    $("results").insertAdjacentHTML("beforeend", html);
    setStatus(data.total === 0
      ? "No listings match. Try clearing a filter — or hit “Refresh listings” if the board is empty."
      : `Showing ${Math.min(state.offset + data.jobs.length, data.total)} of ${data.total} listing(s).`);
    $("btn-more").hidden = state.newToday ||
      (state.offset + data.jobs.length >= data.total);
    state.offset += data.jobs.length;
    wireScoreButtons();
  } catch (e) {
    setStatus("Could not load listings: " + e.message);
  }
}

function readInputs() {
  state.role = $("q").value.trim();
  state.location = $("loc").value.trim();
}

function toggleChip(id, key, onToggle) {
  const el = $(id);
  el.addEventListener("click", () => {
    state[key] = !state[key];
    el.setAttribute("aria-pressed", String(state[key]));
    el.classList.toggle("on", state[key]);
    if (onToggle) onToggle(state[key]);
    readInputs();
    load(true);
  });
}

toggleChip("chip-remote", "remote");
toggleChip("chip-salary", "salaryKnown");
toggleChip("chip-today", "newToday");
toggleChip("chip-expired", "includeExpired");
toggleChip("chip-lagos", "lagosOn", (on) => {
  $("loc").value = on ? "Lagos" : "";
});

$("btn-search").addEventListener("click", () => { readInputs(); load(true); });
$("q").addEventListener("keydown", (e) => { if (e.key === "Enter") { readInputs(); load(true); } });
$("loc").addEventListener("keydown", (e) => { if (e.key === "Enter") { readInputs(); load(true); } });
$("btn-more").addEventListener("click", () => load(false));

$("btn-refresh").addEventListener("click", async () => {
  setStatus("Fetching latest listings from all sources…");
  try {
    const res = await fetch("/api/refresh", { method: "POST" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
    const s = data.summary;
    setStatus(`Refresh done: ${s.inserted} new, ${s.updated} updated, ${s.newly_expired} newly expired.`);
    load(true);
  } catch (e) {
    setStatus("Refresh failed: " + e.message);
  }
});

// --- saved searches (localStorage) ------------------------------------------
const SAVED_KEY = "naija-job-radar.saved-searches";

function getSaved() {
  try { return JSON.parse(localStorage.getItem(SAVED_KEY) || "[]"); }
  catch { return []; }
}

function renderSaved() {
  const box = $("saved");
  const saved = getSaved();
  box.innerHTML = saved.length ? "<span>Saved:</span> " : "";
  saved.forEach((s, i) => {
    const b = document.createElement("button");
    b.className = "chip saved-chip";
    b.textContent = s.label;
    b.addEventListener("click", () => applySaved(s));
    box.appendChild(b);
    const x = document.createElement("button");
    x.className = "chip saved-x";
    x.textContent = "✕";
    x.title = "Remove saved search";
    x.addEventListener("click", () => {
      const all = getSaved(); all.splice(i, 1);
      localStorage.setItem(SAVED_KEY, JSON.stringify(all));
      renderSaved();
    });
    box.appendChild(x);
  });
}

function applySaved(s) {
  $("q").value = s.role || "";
  $("loc").value = s.location || "";
  for (const [id, key] of [["chip-remote", "remote"],
                           ["chip-salary", "salaryKnown"],
                           ["chip-today", "newToday"],
                           ["chip-expired", "includeExpired"]]) {
    state[key] = !!s[key];
    $(id).setAttribute("aria-pressed", String(state[key]));
    $(id).classList.toggle("on", state[key]);
  }
  readInputs();
  load(true);
}

$("btn-save").addEventListener("click", () => {
  readInputs();
  const parts = [state.role, state.location,
                 state.remote && "Remote", state.salaryKnown && "Salary shown",
                 state.newToday && "New today"].filter(Boolean);
  const label = parts.join(" · ") || "All jobs";
  const saved = getSaved();
  saved.push({ label, role: state.role, location: state.location,
               remote: state.remote, salaryKnown: state.salaryKnown,
               newToday: state.newToday, includeExpired: state.includeExpired });
  localStorage.setItem(SAVED_KEY, JSON.stringify(saved.slice(-12)));
  renderSaved();
  setStatus("Search saved on this device.");
});

// --- CV match ----------------------------------------------------------------
function wireScoreButtons() {
  document.querySelectorAll("button.score").forEach((btn) => {
    btn.onclick = async () => {
      const status = $("cv-status");
      status.textContent = "Scoring…";
      try {
        const res = await fetch("/api/cv-match", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            job_id: Number(btn.dataset.jobId),
            cv_text: $("cv-text").value,
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
        status.textContent = `Match score: ${data.score}/100 — ` +
          (data.reasons || []).join("; ");
      } catch (e) {
        status.textContent = e.message;
      }
      status.scrollIntoView({ behavior: "smooth", block: "center" });
    };
  });
}

renderSaved();
load(true);
