#!/usr/bin/env python3 -I
"""How old was each posting when you applied, and how fast did companies answer? Read-only, no network, no personal data.

usage: python3 -I latency.py [folder=.] [--responses responses.csv]

Inputs
  applications.jsonl   written by livefilter.py, one line per `CONFIRMED <company> | <role> | posted=<ISO|unknown> | <url>`
  responses.csv        optional, YOU fill it from your mailbox: header `company,kind,date`
                       kind = ack | reject | next_step (interview, test, call)   date = ISO-8601, e.g. 2026-11-04T11:25Z

Output
  1. Age of the posting at the moment you applied (applied_at - posted), in buckets, with the share whose date is unknown.
  2. With responses.csv: per age bucket, how many applications got a rejection or a next step, and how long the answer took
     (hours since the application, NOT since the posting).
Every number prints its n. Small samples are flagged. Nothing here proves causation: it is a table to look at, not a verdict.
"""
import csv, json, os, re, statistics, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python3 -I does not add the script folder
from postdate import age_hours, bucket, bucket_order, to_epoch

MIN_N = 10  # below this a bucket is flagged "small sample"


def norm(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def load_apps(path):
    apps = []
    if not os.path.exists(path):
        return apps
    for line in open(path, errors="replace"):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("company") and to_epoch(d.get("applied_at")) is not None:
            apps.append(d)
    return apps


def load_responses(path):
    out = {}
    if not path or not os.path.exists(path):
        return out
    for r in csv.DictReader(open(path, newline="", errors="replace")):
        t, kind = to_epoch(r.get("date")), (r.get("kind") or "").strip().lower()
        if t is None or kind not in ("ack", "reject", "next_step"):
            continue
        out.setdefault(norm(r.get("company", "")), []).append((kind, t))
    return out


def analyse(apps, responses):
    """-> {bucket: {'n', 'reject', 'next', 'answer_h': [...]}}; one answer per application = the first reject/next_step after it."""
    rows = {b: dict(n=0, reject=0, next=0, answer_h=[]) for b in bucket_order()}
    for a in apps:
        b = bucket(age_hours(a.get("posted"), a["applied_at"]))
        row = rows[b]
        row["n"] += 1
        t0 = to_epoch(a["applied_at"])
        later = sorted((t, k) for k, t in responses.get(norm(a["company"]), []) if k != "ack" and t >= t0)
        if later:
            t, k = later[0]
            row["reject" if k == "reject" else "next"] += 1
            row["answer_h"].append((t - t0) / 3600.0)
    return rows


def main():
    args = sys.argv[1:]
    resp_path = None
    if "--responses" in args:
        i = args.index("--responses")
        resp_path = args[i + 1] if i + 1 < len(args) else None
        args = args[:i] + args[i + 2:]
    folder = args[0] if args else "."
    apps = load_apps(os.path.join(folder, "applications.jsonl"))
    if not apps:
        print("No application records yet (applications.jsonl is written by livefilter.py when an agent prints a CONFIRMED line).")
        return
    responses = load_responses(resp_path)
    rows = analyse(apps, responses)
    known = [a for a in apps if age_hours(a.get("posted"), a["applied_at"]) is not None]
    ages = sorted(age_hours(a["posted"], a["applied_at"]) for a in known)
    print("Applications: %d | posting date known: %d (%.0f%%) | unknown: %d" % (
        len(apps), len(known), 100.0 * len(known) / len(apps), len(apps) - len(known)))
    if ages:
        print("Posting age at application: median %.1f h | min %.1f h | max %.1f h   (age = applied_at - posted)" % (
            statistics.median(ages), ages[0], ages[-1]))
    print()
    head = "%-9s %5s" % ("age", "n")
    if responses:
        head += " %7s %9s %14s" % ("reject", "next step", "median answer h")
    print(head)
    for b in bucket_order():
        r = rows[b]
        if not r["n"]:
            continue
        line = "%-9s %5d" % (b, r["n"])
        if responses:
            med = "%.1f" % statistics.median(r["answer_h"]) if r["answer_h"] else "n/a"
            line += " %7d %9d %14s" % (r["reject"], r["next"], med)
        print(line + ("   small sample" if r["n"] < MIN_N else ""))
    print()
    if responses:
        print("Answer delay = first reject/next_step date - applied_at (time since YOU applied, not since the posting went up).")
        print("A company with no row in responses.csv counts as 'no answer yet', which is not the same as 'no answer ever'.")
    else:
        print("Add --responses responses.csv (company,kind,date) to see rejections and next steps per age bucket.")
    print("Reminder: posted=unknown means the board did not show a date; those rows are never guessed.")


if __name__ == "__main__":
    main()
