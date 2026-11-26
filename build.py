#!/usr/bin/env python3
"""Gold: everything decided by a rule or a person on top of the pages as printed."""
from __future__ import annotations

import re

from markers import find_markers, strip_marks
from parse import PAGE_MARK

# On a paragraph's first words, diacritics removed. First match wins.
OPENINGS = [
    ("heading", re.compile(r"^(﷽|(كتاب|باب)\b)")),
    ("note", re.compile(r"^و?تابعه")),
    ("firabri_addition", re.compile(r"^قال الفربري")),
    ("author_comment", re.compile(r"^قال أبو عبد الله")),
    ("unnumbered", re.compile(r"^و?(حدثنا|حدثني|أخبرنا|أخبرني)(ه|ها)?\b")),
]
CHAINS = ("numbered", "unnumbered")


def _opening(text: str):
    start = strip_marks(text)[0].strip()
    return next((kind for kind, pattern in OPENINGS if pattern.match(start)), None)


def _paragraphs(body: str):
    at = 0
    for text in body.split("\n"):
        yield at, text
        at += len(text) + 1


def segments(pages: list) -> list:
    """The book as one stream, cut only at a number marker, a heading or a new chain."""
    out: list = []
    current = None
    previous_page = None
    waiting: list = []  # page marks met before any segment could take them

    for page in pages:
        page_id, body = page["page_id"], page["body"]
        if previous_page != (page["book_id"], page_id - 1):
            current = None
        previous_page = (page["book_id"], page_id)

        def add(start, end):
            text = body[start:end]
            start += len(text) - len(text.lstrip())
            end -= len(text) - len(text.rstrip())
            if start >= end:
                return
            spans = current["spans"]
            if spans and spans[-1][0] == page_id and not body[spans[-1][2]:start].strip():
                spans[-1][2] = end
            else:
                spans.append([page_id, start, end])

        def open_segment(kind, start, marker=None, open_start=False):
            segment = {
                "segment_id": f"{page['book_id']}:{page_id}:{start}",
                "kind": kind,
                "numbers": list(marker.numbers) if marker else [],
                "sub": marker.sub if marker else None,
                "local": marker.local if marker else None,
                "kitab": page["path"][0] if page["path"] else None,
                "marker": [page_id, marker.start, marker.end] if marker else None,
                "spans": [],
                "open_start": open_start,
            }
            out.append(segment)
            while waiting:
                segment["spans"].append(waiting.pop(0))
            return segment

        markers = find_markers(body)
        for start, text in _paragraphs(body):
            end = start + len(text)
            if not text.strip():
                continue
            if PAGE_MARK.fullmatch(text.strip()):
                if current is None:
                    waiting.append([page_id, start + text.index("⦗"), start + text.index("⦘") + 1])
                else:
                    add(start, end)
                continue
            inside = [m for m in markers if start <= m.start < end]
            head_end = inside[0].start if inside else end
            if body[start:head_end].strip():
                kind = _opening(body[start:head_end])
                if kind is None and current is not None and current["kind"] == "heading":
                    kind = "chapter_text"
                if kind is not None:
                    current = open_segment(kind, start)
                elif current is None:
                    current = open_segment("unnumbered", start, open_start=True)
                add(start, head_end)
            for i, marker in enumerate(inside):
                current = open_segment("numbered", marker.start, marker)
                add(marker.end, inside[i + 1].start if i + 1 < len(inside) else end)
    return out


def relations(segments: list, pages: list) -> list:
    """A number printed while a quotation is still open continues the same matn."""
    bodies = {p["page_id"]: p["body"] for p in pages}
    out = []
    open_quotes = 0
    previous = None
    for segment in segments:
        first_page = segment["marker"][0] if segment["marker"] else None
        if (
            segment["kind"] == "numbered"
            and previous is not None
            and previous["kind"] in CHAINS
            and open_quotes > 0
            and previous["spans"]
            and first_page - previous["spans"][-1][0] in (0, 1)
        ):
            out.append(
                {
                    "from": segment["segment_id"],
                    "to": previous["segment_id"],
                    "type": "continues_matn",
                    "rule": "marker_inside_quote",
                    "status": "auto",
                }
            )
        else:
            open_quotes = 0
        text = "".join(bodies[page_id][a:b] for page_id, a, b in segment["spans"])
        open_quotes += text.count("«") - text.count("»")
        previous = segment
    return out
