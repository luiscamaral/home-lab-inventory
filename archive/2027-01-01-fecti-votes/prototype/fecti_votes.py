#!/usr/bin/env python3
"""Pull project names and current votes from a FECTI category.

Reads the category page, then opens each project page and reads
the title and the heart count. It never calls the /votar/ link,
because that would cast a vote.

Usage:
  python3 fecti_votes.py                 # category 15, table output
  python3 fecti_votes.py --csv out.csv   # also save CSV
  python3 fecti_votes.py --category 12 --json
"""
import argparse, csv, html, json, re, sys, time, urllib.request
from datetime import datetime

BASE = "https://fecti.cecierj.edu.br/mostra/2026"
UA = "Mozilla/5.0 (fecti-votes script)"

LINK_RE = re.compile(r'<h2><a href="(%s/trabalho/(\d+))">' % re.escape(BASE))
TITLE_RE = re.compile(r'<div class="title">\s*<h2>(.*?)</h2>', re.S)
VOTES_RE = re.compile(r'/votar/\d+">.*?fa-heart"></i>(?:&nbsp;|\s)*(\d+)', re.S)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def clean(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", s)).split())


def fetch(category=15, delay=0.3, log=True):
    """Return (rows sorted by votes, timestamp) for one category."""
    cat_url = f"{BASE}/categoria/{category}"
    seen, projects = set(), []
    for url, pid in LINK_RE.findall(get(cat_url)):
        if pid not in seen:
            seen.add(pid)
            projects.append((pid, url))
    if not projects:
        raise RuntimeError(f"No projects found on {cat_url}")

    rows = []
    for i, (pid, url) in enumerate(projects, 1):
        page = get(url)
        t, v = TITLE_RE.search(page), VOTES_RE.search(page)
        rows.append({
            "id": int(pid),
            "name": clean(t.group(1)) if t else "?",
            "votes": int(v.group(1)) if v else None,
            "url": url,
        })
        if log:
            print(f"[{i}/{len(projects)}] {pid}", file=sys.stderr)
        time.sleep(delay)

    rows.sort(key=lambda r: (-(r["votes"] or 0), r["name"]))
    return rows, datetime.now().astimezone().isoformat(timespec="seconds")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--category", type=int, default=15)
    ap.add_argument("--csv", help="write results to this CSV file")
    ap.add_argument("--json", action="store_true", help="print JSON instead of a table")
    ap.add_argument("--delay", type=float, default=0.3, help="seconds between requests")
    a = ap.parse_args()

    rows, stamp = fetch(a.category, a.delay)

    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["rank", "id", "name", "votes", "url", "collected_at"])
            w.writeheader()
            for n, r in enumerate(rows, 1):
                w.writerow({"rank": n, **r, "collected_at": stamp})
        print(f"Saved {a.csv}", file=sys.stderr)

    if a.json:
        print(json.dumps({"category": a.category, "collected_at": stamp, "projects": rows},
                         ensure_ascii=False, indent=2))
    else:
        print(f"\nCategory {a.category} - {stamp} - {len(rows)} projects\n")
        print(f"{'#':>3} {'Votes':>5}  {'ID':>5}  Name")
        for n, r in enumerate(rows, 1):
            print(f"{n:>3} {r['votes'] if r['votes'] is not None else '?':>5}  {r['id']:>5}  {r['name']}")
        print(f"\nTotal votes: {sum(r['votes'] or 0 for r in rows)}")


if __name__ == "__main__":
    main()
