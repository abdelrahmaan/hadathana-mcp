#!/usr/bin/env python3
"""Fetch shamela.ws pages and narrator profiles, exactly as sent, into data/bronze.

    python3 fetch.py 711 --pages-file tests/gold/pages-711.txt --narrators

A run sends at most 1500 requests unless --limit raises it, which is the owner's choice.
A whole book in one command (keeps a Mac awake while it runs):

    caffeinate -i python3 fetch.py 711 --pages 1-9037 --narrators --limit 20000

Saved files are never asked for again, so a run that stops continues where it was.
One request at a time with a pause; a refusal stops everything for a day.
"""
from __future__ import annotations

import argparse
import gzip
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Callable, Iterable, Optional

BASE = "https://shamela.ws"
DATA = Path(__file__).parent / "data"
# The site publishes no limit. The pause, run limit, waits, cool-down and failure count below
# are all cautious guesses, not measurements.
PAUSE = 3.0
LIMIT = 1500
ATTEMPTS = 3
TIMEOUT = 40
BACKOFF = (30, 60, 120)
COOL_DOWN = 24 * 3600
MAX_FAILURES = 5
PLACEHOLDERS = {"0", "1", "2"}  # "a woman", "and others": not one person
PROFILE = re.compile(r"<b[^>]*>\s*الاسم".encode())


def parse_ranges(spec: str) -> list[int]:
    numbers = set()
    for part in spec.split(","):
        first, _, last = part.strip().partition("-")
        numbers.update(range(int(first), int(last or first) + 1))
    return sorted(numbers)


def http_get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "shamela-fetch/1.0"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        if response.headers.get("cf-mitigated"):
            raise urllib.error.HTTPError(url, 403, "challenge page", response.headers, None)
        return response.read()


def _is_whole(url: str, body: bytes) -> bool:
    """All of the page that was asked for, not a cut-off or a stand-in answered with 200."""
    if not body.rstrip().endswith(b"</html>"):
        return False
    page = re.search(r"/book/\d+/(\d+)$", url)
    if page:
        return bool(re.search(rf'data-page-id="{page[1]}"[^>]*>(?!\s*</div>)'.encode(), body))
    return bool(PROFILE.search(body)) if "/narrator/" in url else True


def fetch_one(
    url: str,
    dest: Path,
    get: Callable[[str], bytes] = http_get,
    sleep: Callable[[float], None] = time.sleep,
    attempts: int = ATTEMPTS,
) -> str:
    """One of: fetched, cached, missing, refused, failed."""
    if dest.exists():
        return "cached"
    for attempt in range(attempts):
        wait = BACKOFF[attempt]
        try:
            body = get(url)
        except urllib.error.HTTPError as error:
            headers = error.headers or {}
            if error.code == 403 or headers.get("cf-mitigated"):
                return "refused"
            if error.code == 404:
                return "missing"
            if error.code != 429 and error.code < 500:
                return "failed"
            asked = headers.get("Retry-After", "")
            wait = int(asked) if asked.isdigit() else wait
        except (OSError, http.client.HTTPException):
            pass
        else:
            if _is_whole(url, body):
                dest.parent.mkdir(parents=True, exist_ok=True)
                partial = dest.with_name(dest.name + ".tmp")
                partial.write_bytes(gzip.compress(body))
                os.replace(partial, dest)
                return "fetched"
        # The wait after the last attempt protects the site before the next URL.
        sleep(wait)
    return "failed"


def fetch_many(
    jobs: list,
    block_file: Path,
    get: Callable[[str], bytes] = http_get,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], float] = time.time,
    limit: int = LIMIT,
    report: Callable[[str, str], None] = lambda url, status: None,
) -> str:
    """Fetch (url, dest) pairs in order. One of: done, limit, stopped."""
    if block_file.exists() and now() - json.loads(block_file.read_text())["at"] < COOL_DOWN:
        return "stopped"
    requests = failures = 0

    def counted(url):
        nonlocal requests
        requests += 1
        return get(url)

    for url, dest in jobs:
        if dest.exists():
            report(url, "cached")
            continue
        if requests >= limit:
            return "limit"
        if requests:
            sleep(PAUSE)
        status = fetch_one(url, dest, counted, sleep, min(ATTEMPTS, limit - requests))
        report(url, status)
        if status == "refused":
            block_file.parent.mkdir(parents=True, exist_ok=True)
            block_file.write_text(json.dumps({"url": url, "status": status, "at": now()}))
            return "stopped"
        if status == "missing" and "/narrator/" in url:
            dest.parent.mkdir(parents=True, exist_ok=True)
            (dest.parent / f"{url.rsplit('/', 1)[1]}.missing").touch()
        failures = failures + 1 if status == "failed" else 0
        if failures >= MAX_FAILURES:
            return "stopped"
    return "done"


def narrator_jobs(pages: Iterable[bytes], folder: Path) -> list[tuple[str, Path]]:
    """Each narrator the pages link to, once, unless already saved or known to be missing."""
    ids = set()
    for page in pages:
        ids.update(i.decode() for i in re.findall(rb"shamela\.ws/narrator/(\d+)", page))
    return [
        (f"{BASE}/narrator/{i}", folder / f"{i}.html.gz")
        for i in sorted(ids - PLACEHOLDERS, key=int)
        if not (folder / f"{i}.html.gz").exists() and not (folder / f"{i}.missing").exists()
    ]


def main(argv: Optional[list] = None, get: Callable[[str], bytes] = http_get, sleep=time.sleep) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("book", type=int)
    wanted = parser.add_mutually_exclusive_group()
    wanted.add_argument("--pages", help="page ids such as 5,79-83 or 1-9037")
    wanted.add_argument("--pages-file", type=Path, help="a file holding such a list")
    parser.add_argument("--narrators", action="store_true", help="also fetch every narrator the saved pages link to")
    parser.add_argument("--limit", type=int, default=LIMIT, help=f"most requests in this run (default {LIMIT})")
    parser.add_argument("--data", type=Path, default=DATA)
    args = parser.parse_args(argv)

    bronze = args.data / "bronze"
    book = bronze / str(args.book)
    book.mkdir(parents=True, exist_ok=True)
    counts: Counter = Counter()
    requests = 0

    def counted(url):
        nonlocal requests
        requests += 1
        return get(url)

    def run(jobs: list) -> str:
        # A page that failed before goes last, so a few bad ones cannot stop every run at the start.
        history = book / "fetch_log.jsonl"
        lines = history.read_text(encoding="utf-8").splitlines() if history.exists() else []
        last = {entry["url"]: entry["status"] for entry in map(json.loads, lines)}
        jobs = sorted(jobs, key=lambda job: last.get(job[0]) == "failed")

        def report(url, status):
            counts[status] += 1
            with open(book / "fetch_log.jsonl", "a", encoding="utf-8") as log:
                log.write(json.dumps({"url": url, "status": status, "at": time.time()}) + "\n")
            if status != "cached":
                print(f"{status}: {url}", flush=True)

        return fetch_many(
            jobs, bronze / "blocked.json", get=counted, sleep=sleep, limit=args.limit - requests, report=report
        )

    outcome = "done"
    spec = args.pages_file.read_text(encoding="utf-8") if args.pages_file else args.pages
    if spec:
        outcome = run(
            [(f"{BASE}/book/{args.book}/{i}", book / "pages" / f"{i}.html.gz") for i in parse_ranges(spec)]
        )
    if args.narrators and outcome == "done":
        pages = (gzip.decompress(f.read_bytes()) for f in sorted((book / "pages").glob("*.html.gz")))
        outcome = run(narrator_jobs(pages, bronze / "narrators"))

    print(f"{outcome}: {dict(counts)}, {requests} requests")
    if outcome != "done" or counts["failed"] or counts["missing"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
