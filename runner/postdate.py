"""Posting-date helpers shared by watcher.py, livefilter.py and latency.py. Standard library only, no network.

Why this exists: the age of a posting must come from the field that says when it was FIRST published
(Ashby `publishedAt`, Greenhouse `first_published`, Lever `createdAt`). Greenhouse's `updated_at` changes on every edit and makes
months-old postings look fresh, so it is never used here. When the date is not known the answer is None, never a guess."""
import datetime as dt
import math
import re

BUCKETS = ((6, "<6h"), (12, "6-12h"), (24, "12-24h"), (48, "24-48h"))
UNKNOWN = "unknown"


def to_epoch(v):
    """ISO-8601 string, epoch seconds or epoch milliseconds -> epoch seconds (float), or None if it cannot be read."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        v = float(v)
        if not math.isfinite(v) or v <= 0:
            return None
        return v / 1000.0 if v > 1e11 else v  # Lever sends milliseconds
    s = str(v).strip()
    if not s or s.lower() in (UNKNOWN, "none", "null", "n/a"):
        return None
    if re.fullmatch(r"\d{10,13}", s):
        return to_epoch(int(s))
    s = re.sub(r"Z$", "+00:00", s)
    s = re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", s)  # +0100 -> +01:00
    try:
        d = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)  # a date without a zone is read as UTC
    return d.timestamp()


def age_hours(posted, applied):
    """Hours between publication and application, or None if either date is unknown or the result is negative."""
    p, a = to_epoch(posted), to_epoch(applied)
    if p is None or a is None or a < p:
        return None
    return (a - p) / 3600.0


def bucket(h):
    """Label of the posting-age bucket for `h` hours (None -> 'unknown')."""
    if h is None:
        return UNKNOWN
    for limit, label in BUCKETS:
        if h < limit:
            return label
    return "48h+"


def bucket_order():
    return [label for _, label in BUCKETS] + ["48h+", UNKNOWN]
