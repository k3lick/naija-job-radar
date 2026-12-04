"""RSS parsers for the verified public sources.

Extraction is deliberately conservative: a field is only filled when the
source itself states it. Salary and location are copied verbatim from the
source text when present, and left empty otherwise. Nothing is guessed.
"""
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

# --- small helpers -----------------------------------------------------------

def _clean(text):
    if text is None:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def _parse_date(value):
    """Parse an RSS pubDate / expiry date to ISO-8601 UTC, or None."""
    if not value:
        return None
    value = value.strip()
    try:
        dt = parsedate_to_datetime(value)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError):
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
                "%d %b %Y %H:%M:%S", "%d %b %Y"):
        try:
            dt = datetime.strptime(value, fmt).replace(tzinfo=timezone.utc)
            return dt.isoformat(timespec="seconds")
        except ValueError:
            continue
    return None


def _excerpt(text, limit=300):
    text = _clean(text)
    return text[:limit] + ("…" if len(text) > limit else "")


_REMOTE_WORD = re.compile(r"\bremote\b", re.I)


def _is_remote(title, location):
    """Remote only when the source says so in the title or location field."""
    return bool(_REMOTE_WORD.search(title or "") or
                _REMOTE_WORD.search(location or ""))


# --- HotNigerianJobs ---------------------------------------------------------
# Feed: https://www.hotnigerianjobs.com/feed/rss.xml
# Items: <title>Role at Company</title>, <link>, <description> (prose; often
# states "The position is located in X." and sometimes "Salary: ..."),
# <pubDate>. Category elements are empty in this feed.

_HNJ_SALARY = re.compile(r"Salary\s*:\s*([^.<]+)", re.I)
_HNJ_LOCATION = re.compile(
    r"(?:position is located in|Location\s*:)\s*([A-Za-z][A-Za-z ]*?)(?:\s+State)?\s*(?:\.|,|$)",
    re.I,
)
_HNJ_TITLE = re.compile(r"^(.*?)\s+at\s+(.+)$", re.I)


def parse_hotnigerianjobs(xml_bytes):
    jobs = []
    root = ET.fromstring(xml_bytes)
    for item in root.iter("item"):
        title_raw = _clean(item.findtext("title"))
        link = _clean(item.findtext("link")) or _clean(item.findtext("guid"))
        desc = _clean(item.findtext("description"))
        if not title_raw or not link:
            continue
        m = _HNJ_TITLE.match(title_raw)
        if m:
            title, company = m.group(1).strip(), m.group(2).strip()
        else:
            title, company = title_raw, ""
        sal = _HNJ_SALARY.search(desc)
        loc = _HNJ_LOCATION.search(desc)
        location = loc.group(1).strip() if loc else ""
        jobs.append({
            "title": title,
            "company": company,
            "location": location,
            "remote": _is_remote(title, location),
            "salary": sal.group(1).strip() if sal else "",
            "description": _excerpt(desc),
            "category": "",
            "source_name": "HotNigerianJobs",
            "source_url": link,
            "posted_at": _parse_date(item.findtext("pubDate")),
            "expires_at": None,  # this feed states no deadline
        })
    return jobs


# --- MyJobMag ----------------------------------------------------------------
# Feed: https://www.myjobmag.com/aggregate_feed.xml
# Items carry structured fields: position, company, location, region,
# salary, industry, expiryDate, pubDate, link.

def parse_myjobmag(xml_bytes):
    jobs = []
    root = ET.fromstring(xml_bytes)
    for item in root.iter("item"):
        title = _clean(item.findtext("position")) or _clean(item.findtext("title"))
        link = _clean(item.findtext("link")) or _clean(item.findtext("guid"))
        if not title or not link:
            continue
        location = _clean(item.findtext("location")) or _clean(
            item.findtext("region"))
        jobs.append({
            "title": title,
            "company": _clean(item.findtext("company")),
            "location": location,
            "remote": _is_remote(title, location),
            "salary": _clean(item.findtext("salary")),
            "description": _excerpt(item.findtext("introduction") or
                                     item.findtext("description")),
            "category": _clean(item.findtext("industry")),
            "source_name": "MyJobMag",
            "source_url": link,
            "posted_at": _parse_date(item.findtext("pubDate")),
            "expires_at": _parse_date(item.findtext("expiryDate")),
        })
    return jobs
