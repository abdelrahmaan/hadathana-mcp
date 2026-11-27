#!/usr/bin/env python3
"""Prove that nothing was lost between the saved pages and the records. Changes nothing.

    python3 check.py 711

The page is read a second time here, with regular expressions rather than parse.py,
so one reader's mistake does not vouch for itself.
"""
from __future__ import annotations

import argparse
import gzip
import re
import sys
from html import unescape
from pathlib import Path

from build import CHAINS, MUSLIM, OVERRIDES, number_overrides
from parse import DATA, load, read_jsonl

BUTTON = re.compile(r'(?s)<a\b[^>]*class="btn_tag[^"]*"[^>]*>.*?</a>')
ANCHOR = re.compile(r'(?s)<span\b[^>]*class="anchor"[^>]*>.*?</span>')
LINK = re.compile(r'<a\b[^>]*href="https://shamela\.ws/narrator/(\d+)"')
# What the book text held on every saved page of 711 and 1681 (2026-11-27). Anything else is a
# change on the site or a shape no reader here was written for: it is reported, never guessed at.
TAGS = {"p", "span", "a", "hr", "br"}
CLASSES = {
    ("span", "anchor"), ("span", "c2"), ("span", "c4"), ("span", "c5"), ("span", "special"),
    ("span", "text-gray fa fa-copy"), ("a", "btn_tag btn btn-sm"), ("p", "hamesh"),
}
HREFS = re.compile(r"#p\d+|https://shamela\.ws/narrator/\d+")
TAG = re.compile(r"<([a-zA-Z][a-zA-Z0-9]*)\b([^>]*)>")


def check_markup(raw: str, where: str) -> list:
    problems = []
    for tag, attrs in TAG.findall(raw):
        found = re.search(r'\bclass="([^"]*)"', attrs)
        href = re.search(r'\bhref="([^"]*)"', attrs)
        if tag not in TAGS:
            problems.append(f"{where}: unknown tag {tag}")
        elif found and (tag, found[1]) not in CLASSES:
            problems.append(f"{where}: unknown class {tag} {found[1]}")
        if href and not HREFS.fullmatch(href[1]):
            problems.append(f"{where}: unknown link {re.sub(r'[0-9]+', 'N', href[1])}")
    return sorted(set(problems), key=problems.index)


def check_page(html: str, page: dict, segments: list) -> list:
    page_id = page["page_id"]
    where = f"book {page['book_id']} page {page_id}"
    start = re.search(rf'<div\b[^>]*class="nass[^"]*"[^>]*data-page-id="{page_id}"[^>]*>', html)
    if not start:
        return [f"{where}: no book text in the saved page"]
    raw = html[start.end() : html.find("</div>", start.end())]
    if "<div" in raw:
        return [f"{where}: a block inside the book text, the second reading cannot vouch for it"]
    problems = check_markup(raw, where)
    raw = ANCHOR.sub("", BUTTON.sub("", raw))

    raw_links, links = LINK.findall(raw), [link["id"] for link in page["links"]]
    if raw_links != links:
        problems.append(f"{where}: links differ, the page has {raw_links} and the record {links}")
    printed = "".join(unescape(re.sub(r"<[^>]*>", "", raw)).split())
    if printed != "".join((page["body"] + page["footnotes"]).split()):
        problems.append(f"{where}: text differs between the saved page and the record")

    body = page["body"]
    covered = [0] * len(body)
    markers = []
    for segment in segments:
        ranges = [span for span in segment["spans"] if span[0] == page_id]
        if segment["marker"] and segment["marker"][0] == page_id:
            ranges.append(segment["marker"])
            markers.append(segment)
        for _, a, b in ranges:
            for i in range(a, min(b, len(body))):
                covered[i] += 1
    for times, label in ((0, "uncovered"), (2, "twice covered")):
        wrong = [i for i, c in enumerate(covered) if min(c, 2) == times and not body[i].isspace()]
        if wrong:
            snippet = " ".join(body[wrong[0] : wrong[0] + 40].split())
            problems.append(f"{where}: {label} text at {wrong[0]} ({len(wrong)} characters): {snippet}")

    special = page["special_number"]
    if markers and special is not None and special != markers[0]["numbers"][0]:
        problems.append(
            f"{where}: the special-number field says {special}, the first printed number is {markers[0]['numbers'][0]}"
        )
    return problems


def check_numbers(segments: list, overrides: list) -> list:
    """Numbers follow each other inside a run of consecutive pages."""
    corrected = number_overrides(segments, overrides)
    problems = []
    last_page = number = local = first_local = kitab = highest = None
    for segment in segments:
        pages = [span[0] for span in segment["spans"]] + ([segment["marker"][0]] if segment["marker"] else [])
        if not pages:
            continue
        if last_page is not None and min(pages) > last_page + 1:
            number = local = first_local = highest = None
        last_page = max(pages)
        if not segment["marker"]:
            continue
        where = f"page {segment['marker'][0]}"
        values = [corrected.get(segment["segment_id"], n) for n in segment["numbers"]]
        if segment["local"] is not None or segment["segment_id"].startswith(f"{MUSLIM}:"):
            if segment["local"] is not None:  # a bracketed number alone has no entry number
                restarted = segment["local"] == 1 and segment["kitab"] != kitab
                # The edition prints one entry number again: on a further route of the same hadith,
                # or on the next hadith when both are told on one chain.
                repeated = segment["local"] in (local, first_local) and values[0] - (number or 0) in (0, 1)
                if local is not None and segment["local"] != local + 1 and not restarted and not repeated:
                    problems.append(f"{where}: local number {segment['local']} after {local}")
                first_local, local = segment["local"], segment["local_end"] or segment["local"]
                kitab, number = segment["kitab"], values[0]
            # Muslim prints an earlier number again where a hadith returns; only a jump ahead is wrong.
            for value in values:
                if highest is not None and value > highest + 1:
                    problems.append(f"{where}: number {value} after {highest}")
                highest = max(highest or value, value)
            continue
        for value in values:
            repeat = value == number and segment["sub"] is not None
            if number is not None and value != number + 1 and not repeat:
                problems.append(f"{where}: number {value} after {number}")
            number = value
    return problems


def check_reach(pages: list, segments: list) -> list:
    """Every linked narrator ends up in a report. A link in a heading, a note or chapter text is
    dropped by build.py, and so is a chain printed there."""
    kind_at: dict = {}
    for segment in segments:
        for page_id, a, b in segment["spans"]:
            kind_at.setdefault(page_id, []).append((a, b, segment["kind"]))
    problems = []
    for page in pages:
        for link in page["links"]:
            kind = next((k for a, b, k in kind_at.get(page["page_id"], []) if a <= link["start"] < b), None)
            if kind not in CHAINS:
                problems.append(f"page {page['page_id']}: narrator {link['id']} is in {kind or 'no segment'}, in no report")
    return problems


def check_pages(pages: list) -> list:
    """The parsed pages are one run with no hole: build.py starts afresh at a gap, silently."""
    problems = []
    ordered = sorted(pages, key=lambda p: p["page_id"])
    for page, following in zip(ordered, ordered[1:]):
        if following["page_id"] > page["page_id"] + 1:
            gap = range(page["page_id"] + 1, following["page_id"])
            problems.append(f"page {gap[0]} missing" if len(gap) == 1 else f"pages {gap[0]}-{gap[-1]} missing")
    for page in ordered:
        if page["next_page_id"] is not None and page["next_page_id"] != page["page_id"] + 1:
            problems.append(f"page {page['page_id']}: next page {page['next_page_id']}, not {page['page_id'] + 1}")
    return problems


def check_special(pages: list, segments: list) -> list:
    """A page with no printed number carries on an earlier hadith; if its special-number field names
    a later one, a hadith is there that no marker was read for. In 1681 on 2026-11-27 each was
    printed only in the footnote, the body a row of dots: 173, 646, 758, 1030, 1712."""
    printed: dict = {}
    for segment in segments:
        if segment["marker"]:
            printed.setdefault(segment["marker"][0], []).extend(segment["numbers"])
    problems, last, previous = [], None, None
    for page in sorted(pages, key=lambda p: p["page_id"]):
        if previous is not None and page["page_id"] != previous + 1:
            last = None
        previous = page["page_id"]
        if page["page_id"] in printed:
            last = printed[page["page_id"]][-1]
        elif page["special_number"] is not None and last is not None and page["special_number"] > last:
            problems.append(
                f"page {page['page_id']}: the special-number field says {page['special_number']}, "
                f"but no number is printed and the last was {last}"
            )
            last = page["special_number"]
    return problems


def check_overrides(pages: list, segments: list, overrides: list) -> list:
    """A correction whose page was read but whose link or number is no longer there."""
    by_id = {(p["book_id"], p["page_id"]): p for p in pages}
    matched = set(number_overrides(segments, overrides))
    marked: dict = {}
    for segment in segments:
        if segment["marker"]:
            key = (int(segment["segment_id"].split(":")[0]), segment["marker"][0])
            marked.setdefault(key, []).append(segment["segment_id"])
    problems = []
    for o in overrides:
        key = (o["book"], o["page"])
        if key not in by_id:
            continue
        if o["type"] == "narrator" and o["shamela_id"] not in {link["id"] for link in by_id[key]["links"]}:
            problems.append(f"page {o['page']}: the override for narrator {o['shamela_id']} finds no such link")
        elif o["type"] == "number":
            at = marked.get(key, [])
            if o["marker_index"] >= len(at) or at[o["marker_index"]] not in matched:
                problems.append(f"page {o['page']}: the override for number {o['number']} finds no marker {o['marker_index']}")
    return problems


def check_links(pages: list, segments: list, relations: list) -> list:
    """Printed-page marks only go forward; relations point somewhere and never in a circle."""
    problems = []
    last: dict = {}
    for page in sorted(pages, key=lambda p: p["page_id"]):
        key = (page["book_id"], page["part"])
        for mark in page["page_marks"]:
            if mark["number"] <= last.get(key, 0):
                problems.append(f"page {page['page_id']}: page mark {mark['number']} after {last[key]}")
            last[key] = mark["number"]

    known = {s["segment_id"] for s in segments}
    follows: dict = {}
    for relation in relations:
        for end in (relation["from"], relation["to"]):
            if end not in known:
                problems.append(f"relation points at unknown segment {end}")
        follows.setdefault(relation["from"], []).append(relation["to"])
    finished: set = set()

    def walk(node, trail):
        if node in trail:
            problems.append(f"relation cycle through {node}")
        elif node not in finished:
            for following in follows.get(node, []):
                walk(following, trail | {node})
            finished.add(node)

    for node in follows:
        walk(node, frozenset())
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("book", type=int)
    parser.add_argument("--data", type=Path, default=DATA)
    args = parser.parse_args()

    pages = load(args.book, args.data)
    gold = args.data / "gold" / "shamela_v2" / str(args.book)
    segments = read_jsonl(gold / "segments.jsonl")
    relations = read_jsonl(gold / "relations.jsonl")
    bronze = args.data / "bronze" / str(args.book) / "pages"

    problems = []
    saved = {int(f.name.split(".")[0]) for f in bronze.glob("*.html.gz")}
    for page_id in sorted(saved - {p["page_id"] for p in pages}):
        problems.append(f"page {page_id}: saved but not parsed")
    for page in pages:
        html = gzip.decompress((bronze / f"{page['page_id']}.html.gz").read_bytes()).decode("utf-8")
        problems += check_page(html, page, segments)
    overrides = read_jsonl(OVERRIDES)
    problems += check_pages(pages)
    problems += check_numbers(segments, overrides)
    problems += check_special(pages, segments)
    problems += check_links(pages, segments, relations)
    problems += check_reach(pages, segments)
    problems += check_overrides(pages, segments, overrides)

    for line in problems:
        print(line)
    print(f"{len(pages)} pages checked, {len(problems)} problems")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
