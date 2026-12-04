"""Tests for naija-job-radar. Run: python3 -m unittest discover -s tests

All listings used here come from tests/fixtures/ — hand-made samples
modelled on the real feed structures. They are test data only and are
never shipped as real listings (the production DB starts empty).
"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv_match
import parsers
from db import JobStore

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def load_fixture(name):
    with open(os.path.join(FIXTURES, name), "rb") as fh:
        return fh.read()


class ParserTests(unittest.TestCase):
    def test_hotjobs_parse_fields(self):
        jobs = parsers.parse_hotnigerianjobs(load_fixture("hotjobs_sample.xml"))
        # 4 items in fixture, one has no link -> skipped
        self.assertEqual(len(jobs), 3)
        first = jobs[0]
        self.assertEqual(first["title"], "Backend Developer")
        self.assertEqual(first["company"], "Example Fintech Ltd")
        self.assertEqual(first["location"], "Lagos")
        self.assertEqual(first["salary"], "N450,000 per month")
        self.assertFalse(first["remote"])
        self.assertTrue(first["source_url"].startswith("https://"))
        self.assertIsNotNone(first["posted_at"])
        self.assertIsNone(first["expires_at"])  # feed states no deadline

    def test_hotjobs_remote_and_empty_fields(self):
        jobs = parsers.parse_hotnigerianjobs(load_fixture("hotjobs_sample.xml"))
        remote_job = jobs[1]
        self.assertTrue(remote_job["remote"])  # "Remote" in the title
        self.assertEqual(remote_job["location"], "Abuja")
        self.assertEqual(remote_job["salary"], "")  # not stated -> empty
        bare = jobs[2]
        self.assertEqual(bare["location"], "")  # not stated -> empty
        self.assertEqual(bare["salary"], "")

    def test_myjobmag_parse_fields(self):
        jobs = parsers.parse_myjobmag(load_fixture("myjobmag_sample.xml"))
        self.assertEqual(len(jobs), 2)
        first = jobs[0]
        self.assertEqual(first["title"], "Data Analyst")
        self.assertEqual(first["company"], "Fixture Analytics")
        self.assertEqual(first["location"], "Lagos")
        self.assertEqual(first["category"], "ICT")
        self.assertEqual(first["salary"], "")  # source field empty
        self.assertIsNotNone(first["expires_at"])


class StoreTests(unittest.TestCase):
    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.store = JobStore(self.db_path)
        for job in parsers.parse_hotnigerianjobs(
                load_fixture("hotjobs_sample.xml")):
            self.store.upsert_job(job)
        for job in parsers.parse_myjobmag(load_fixture("myjobmag_sample.xml")):
            self.store.upsert_job(job)

    def tearDown(self):
        self.store.close()
        os.unlink(self.db_path)

    def test_no_listing_without_source_url(self):
        outcome = self.store.upsert_job({
            "title": "Ghost Job", "company": "Nowhere", "source_url": "",
            "source_name": "Test",
        })
        self.assertEqual(outcome, "rejected")
        outcome = self.store.upsert_job({
            "title": "Ghost Job 2", "source_name": "Test",
        })
        self.assertEqual(outcome, "rejected")
        jobs, total = self.store.query_jobs(include_expired=True)
        self.assertEqual(total, 5)  # only the 5 fixture listings
        for job in jobs:
            self.assertTrue(job["source_url"])

    def test_dedupe_by_url(self):
        again = parsers.parse_hotnigerianjobs(
            load_fixture("hotjobs_sample.xml"))[0]
        outcome = self.store.upsert_job(again)
        self.assertEqual(outcome, "updated")
        _, total = self.store.query_jobs(include_expired=True)
        self.assertEqual(total, 5)  # still 5, no duplicate row

    def test_filter_role(self):
        jobs, total = self.store.query_jobs(role="developer")
        self.assertEqual(total, 1)
        self.assertEqual(jobs[0]["title"], "Backend Developer")

    def test_filter_remote(self):
        jobs, total = self.store.query_jobs(remote=True)
        self.assertEqual(total, 1)
        self.assertTrue(jobs[0]["remote"])

    def test_filter_location(self):
        jobs, total = self.store.query_jobs(location="Lagos")
        self.assertEqual(total, 2)
        for job in jobs:
            self.assertIn("Lagos", job["location"])

    def test_filter_salary_known(self):
        jobs, total = self.store.query_jobs(salary_known=True)
        self.assertEqual(total, 1)
        self.assertTrue(jobs[0]["salary"])

    def test_expired_marking(self):
        # The MyJobMag fixture's second item expired 1 Nov 2026 (in the past
        # relative to the fixture's Dec 2026 posting dates).
        jobs, _ = self.store.query_jobs(include_expired=True)
        expired = [j for j in jobs if j["expired"]]
        self.assertEqual(len(expired), 1)
        self.assertEqual(expired[0]["title"], "IT Support Officer")
        # Default query hides expired, but the row still exists.
        _, total = self.store.query_jobs()
        self.assertEqual(total, 4)
        self.assertEqual(self.store.counts()["expired"], 1)

    def test_mark_expired_sweep(self):
        # Insert a job expiring tomorrow, then sweep with a future clock.
        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(
            timespec="seconds")
        self.store.upsert_job({
            "title": "Soon Gone", "company": "Temp Co",
            "source_name": "Test",
            "source_url": "https://example.com/jobs/soon-gone",
            "expires_at": future,
        })
        later = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(
            timespec="seconds")
        marked = self.store.mark_expired(now_iso=later)
        self.assertEqual(marked, 1)
        job = [j for j in self.store.query_jobs(include_expired=True)[0]
               if j["title"] == "Soon Gone"][0]
        self.assertTrue(job["expired"])  # marked, not deleted

    def test_new_today(self):
        today = datetime.now(timezone.utc).date().isoformat()
        self.store.upsert_job({
            "title": "Fresh Role", "company": "New Co", "source_name": "Test",
            "source_url": "https://example.com/jobs/fresh",
            "posted_at": today + "T08:00:00+00:00",
        })
        jobs = self.store.jobs_new_today(today)
        titles = [j["title"] for j in jobs]
        self.assertIn("Fresh Role", titles)


class CvMatchTests(unittest.TestCase):
    def setUp(self):
        self.saved = {k: os.environ.pop(k, None)
                      for k in ("OPENAI_API_KEY", "OPENAI_BASE_URL",
                                "OPENAI_MODEL")}

    def tearDown(self):
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v

    def test_no_key_honest_error(self):
        with self.assertRaises(cv_match.CvMatchError) as ctx:
            cv_match.score_cv({"title": "Dev"}, "some cv text")
        self.assertIn("not configured", str(ctx.exception))

    def test_no_cv_text_honest_error(self):
        os.environ["OPENAI_API_KEY"] = "sk-test-not-a-real-key"
        with self.assertRaises(cv_match.CvMatchError) as ctx:
            cv_match.score_cv({"title": "Dev"}, "   ")
        self.assertIn("No CV text", str(ctx.exception))
        # The error must never leak the key.
        self.assertNotIn("sk-test", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
