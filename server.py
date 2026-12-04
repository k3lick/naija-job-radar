#!/usr/bin/env python3
"""naija-job-radar server: REST API + static frontend (stdlib only).

Endpoints:
  GET  /                  search UI
  GET  /healthz           {"status": "ok", ...}
  GET  /jobs              filters: role, remote=1, location, salary_known=1,
                          include_expired=1, limit, offset
  GET  /jobs/new-today    listings first posted today (server local date)
  POST /api/refresh       fetch all sources now (polite; one pass)
  POST /api/cv-match      optional AI CV scoring (needs OPENAI_API_KEY)
"""
import json
import os
import sys
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cv_match
import fetchers
from db import JobStore
from util import load_dotenv, redact

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8080"))
DB_PATH = os.environ.get("DB_PATH", str(BASE_DIR / "jobs.db"))
STALE_DAYS = int(os.environ.get("STALE_DAYS", "60"))

STORE = None  # set in main()


def _truthy(value):
    return str(value).lower() in ("1", "true", "yes", "on")


class Handler(BaseHTTPRequestHandler):
    server_version = "naija-job-radar/1.0"

    # -- helpers -------------------------------------------------------------
    def _send_json(self, obj, status=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path, content_type):
        try:
            data = Path(path).read_bytes()
        except OSError:
            self._send_json({"error": "not found"}, 404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):  # redacted access log
        sys.stderr.write(redact("%s - %s\n" % (self.address_string(),
                                                fmt % args)))

    # -- routes --------------------------------------------------------------
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        try:
            if path in ("/", "/index.html"):
                self._send_file(WEB_DIR / "index.html",
                                "text/html; charset=utf-8")
            elif path == "/app.js":
                self._send_file(WEB_DIR / "app.js",
                                "text/javascript; charset=utf-8")
            elif path == "/style.css":
                self._send_file(WEB_DIR / "style.css",
                                "text/css; charset=utf-8")
            elif path == "/healthz":
                counts = STORE.counts()
                self._send_json({"status": "ok", **counts,
                                 "cv_match_configured":
                                     cv_match.is_configured()})
            elif path == "/jobs":
                jobs, total = STORE.query_jobs(
                    role=qs.get("role", [""])[0],
                    remote=_truthy(qs.get("remote", ["0"])[0]),
                    location=qs.get("location", [""])[0],
                    salary_known=_truthy(qs.get("salary_known", ["0"])[0]),
                    include_expired=_truthy(
                        qs.get("include_expired", ["0"])[0]),
                    limit=min(int(qs.get("limit", ["50"])[0]), 200),
                    offset=int(qs.get("offset", ["0"])[0]),
                    stale_days=STALE_DAYS,
                )
                self._send_json({"jobs": jobs, "total": total})
            elif path == "/jobs/new-today":
                today = date.today().isoformat()
                jobs = STORE.jobs_new_today(
                    today,
                    include_expired=_truthy(
                        qs.get("include_expired", ["0"])[0]),
                    limit=min(int(qs.get("limit", ["100"])[0]), 200),
                    stale_days=STALE_DAYS,
                )
                self._send_json({"jobs": jobs, "total": len(jobs),
                                 "date": today})
            else:
                self._send_json({"error": "not found"}, 404)
        except Exception as e:
            self._send_json({"error": redact(str(e))}, 500)

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            if parsed.path == "/api/refresh":
                summary = fetchers.refresh_all(STORE)
                self._send_json({"ok": True, "summary": summary})
            elif parsed.path == "/api/cv-match":
                try:
                    payload = json.loads(raw.decode("utf-8") or "{}")
                except (ValueError, UnicodeDecodeError):
                    self._send_json({"error": "invalid JSON body"}, 400)
                    return
                job = STORE.get_job(payload.get("job_id"))
                if job is None:
                    self._send_json({"error": "job not found"}, 404)
                    return
                try:
                    result = cv_match.score_cv(job, payload.get("cv_text", ""))
                except cv_match.CvMatchError as e:
                    self._send_json({"error": redact(str(e))}, 400)
                    return
                self._send_json({"ok": True, **result})
            else:
                self._send_json({"error": "not found"}, 404)
        except Exception as e:
            self._send_json({"error": redact(str(e))}, 500)


def main():
    global STORE
    load_dotenv(str(BASE_DIR / ".env"))
    STORE = JobStore(DB_PATH)
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"naija-job-radar listening on http://{HOST}:{PORT} "
          f"(db: {DB_PATH})")
    print("Run `python3 fetch.py` (or POST /api/refresh) to pull listings.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
