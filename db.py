"""SQLite store for job listings.

Honesty rules enforced here:
- A listing can never be stored without a source URL (checked in code and
  by a NOT NULL + UNIQUE constraint).
- Salary / deadline / location stay empty unless the source stated them;
  this layer never invents values.
- Expired listings are marked (expired=1), never deleted.
"""
import sqlite3
import threading
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    company     TEXT NOT NULL DEFAULT '',
    location    TEXT NOT NULL DEFAULT '',
    remote      INTEGER NOT NULL DEFAULT 0,
    salary      TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    category    TEXT NOT NULL DEFAULT '',
    source_name TEXT NOT NULL,
    source_url  TEXT NOT NULL UNIQUE,
    posted_at   TEXT,
    expires_at  TEXT,
    expired     INTEGER NOT NULL DEFAULT 0,
    first_seen_at TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fetch_state (
    source_name TEXT PRIMARY KEY,
    etag        TEXT,
    last_modified TEXT,
    last_fetched_at TEXT,
    last_status TEXT
);
"""


def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _locked(fn):
    """Serialize JobStore access across server threads."""
    import functools

    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return fn(self, *args, **kwargs)

    return wrapper


class JobStore:
    def __init__(self, db_path):
        self.db_path = db_path
        # The HTTP server is threaded; guard every operation with a lock.
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self._lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    def close(self):
        with self._lock:
            self.conn.close()

    @_locked
    def upsert_job(self, job):
        """Insert or refresh one listing. Returns 'inserted', 'updated' or
        'rejected'. A listing without a source URL is always rejected."""
        url = (job.get("source_url") or "").strip()
        if not url:
            return "rejected"
        title = (job.get("title") or "").strip()
        if not title:
            return "rejected"
        now = _now_iso()
        expires_at = job.get("expires_at") or None
        expired = 1 if (expires_at and expires_at < now) else 0
        cur = self.conn.execute(
            "SELECT id FROM jobs WHERE source_url = ?", (url,)
        )
        row = cur.fetchone()
        fields = (
            title,
            (job.get("company") or "").strip(),
            (job.get("location") or "").strip(),
            1 if job.get("remote") else 0,
            (job.get("salary") or "").strip(),
            (job.get("description") or "").strip(),
            (job.get("category") or "").strip(),
            (job.get("source_name") or "").strip(),
            job.get("posted_at") or None,
            expires_at,
            expired,
            now,
        )
        if row is None:
            self.conn.execute(
                """INSERT INTO jobs
                   (title, company, location, remote, salary, description,
                    category, source_name, source_url, posted_at, expires_at,
                    expired, first_seen_at, last_seen_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                fields[:8] + (url,) + fields[8:] + (now,),
            )
            self.conn.commit()
            return "inserted"
        self.conn.execute(
            """UPDATE jobs SET title=?, company=?, location=?, remote=?,
               salary=?, description=?, category=?, source_name=?,
               posted_at=?, expires_at=?, expired=?, last_seen_at=?
               WHERE source_url=?""",
            fields + (url,),
        )
        self.conn.commit()
        return "updated"

    @_locked
    def mark_expired(self, now_iso=None):
        """Mark listings whose source-stated expiry date has passed.
        Returns how many were newly marked. Never deletes anything."""
        now_iso = now_iso or _now_iso()
        cur = self.conn.execute(
            """UPDATE jobs SET expired=1
               WHERE expired=0 AND expires_at IS NOT NULL AND expires_at < ?""",
            (now_iso,),
        )
        self.conn.commit()
        return cur.rowcount

    @_locked
    def query_jobs(self, role="", remote=False, location="",
                   salary_known=False, include_expired=False,
                   limit=50, offset=0, stale_days=60):
        clauses = []
        params = []
        if not include_expired:
            clauses.append("expired=0")
        if role:
            clauses.append(
                "(title LIKE ? OR company LIKE ? OR description LIKE ? "
                "OR category LIKE ?)"
            )
            like = "%" + role + "%"
            params += [like, like, like, like]
        if remote:
            clauses.append("remote=1")
        if location:
            clauses.append("location LIKE ?")
            params.append("%" + location + "%")
        if salary_known:
            clauses.append("salary != ''")
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        total = self.conn.execute(
            "SELECT COUNT(*) FROM jobs" + where, params
        ).fetchone()[0]
        rows = self.conn.execute(
            "SELECT * FROM jobs" + where +
            " ORDER BY COALESCE(posted_at, first_seen_at) DESC, id DESC"
            " LIMIT ? OFFSET ?",
            params + [int(limit), int(offset)],
        ).fetchall()
        return [self._row_to_dict(r, stale_days) for r in rows], total

    @_locked
    def jobs_new_today(self, today_iso_date, include_expired=False,
                       limit=100, stale_days=60):
        clauses = ["substr(COALESCE(posted_at, first_seen_at), 1, 10) = ?"]
        params = [today_iso_date]
        if not include_expired:
            clauses.append("expired=0")
        rows = self.conn.execute(
            "SELECT * FROM jobs WHERE " + " AND ".join(clauses) +
            " ORDER BY COALESCE(posted_at, first_seen_at) DESC, id DESC"
            " LIMIT ?",
            params + [int(limit)],
        ).fetchall()
        return [self._row_to_dict(r, stale_days) for r in rows]

    @_locked
    def get_job(self, job_id, stale_days=60):
        row = self.conn.execute(
            "SELECT * FROM jobs WHERE id = ?", (job_id,)
        ).fetchone()
        return self._row_to_dict(row, stale_days) if row else None

    @_locked
    def counts(self):
        total = self.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        expired = self.conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE expired=1"
        ).fetchone()[0]
        return {"total": total, "expired": expired,
                "active": total - expired}

    @_locked
    def get_fetch_state(self, source_name):
        row = self.conn.execute(
            "SELECT * FROM fetch_state WHERE source_name = ?", (source_name,)
        ).fetchone()
        return dict(row) if row else None

    @_locked
    def set_fetch_state(self, source_name, etag=None, last_modified=None,
                        status="ok"):
        self.conn.execute(
            """INSERT INTO fetch_state
               (source_name, etag, last_modified, last_fetched_at, last_status)
               VALUES (?,?,?,?,?)
               ON CONFLICT(source_name) DO UPDATE SET
                 etag=excluded.etag, last_modified=excluded.last_modified,
                 last_fetched_at=excluded.last_fetched_at,
                 last_status=excluded.last_status""",
            (source_name, etag, last_modified, _now_iso(), status),
        )
        self.conn.commit()

    @staticmethod
    def _row_to_dict(row, stale_days=60):
        d = dict(row)
        d["remote"] = bool(d["remote"])
        d["expired"] = bool(d["expired"])
        # "Stale" is a display hint only: the source gave no expiry date but
        # the listing is old. It is NOT proof the job is closed.
        d["stale"] = False
        if not d["expired"] and not d.get("expires_at") and d.get("posted_at"):
            try:
                posted = datetime.fromisoformat(d["posted_at"])
                age = datetime.now(timezone.utc) - posted
                d["stale"] = age.days > stale_days
            except ValueError:
                pass
        return d
