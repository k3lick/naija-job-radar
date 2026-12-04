#!/usr/bin/env python3
"""Fetch listings from all configured sources once, politely.

Usage: python3 fetch.py [--db path/to/jobs.db]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fetchers
from db import JobStore
from util import load_dotenv, redact


def main():
    load_dotenv()
    ap = argparse.ArgumentParser(description="Fetch job listings once.")
    ap.add_argument("--db", default=os.environ.get("DB_PATH", "jobs.db"))
    args = ap.parse_args()
    store = JobStore(args.db)
    try:
        summary = fetchers.refresh_all(store)
    finally:
        store.close()
    print(redact(json.dumps(summary, indent=2)))


if __name__ == "__main__":
    main()
