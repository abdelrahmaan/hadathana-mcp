"""Pages for the tests: real saved pages from tests/fixtures, or small made-up ones."""
from __future__ import annotations

import gzip
import unicodedata
from pathlib import Path

from parse import parse_page, read_jsonl

ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"
OVERRIDES = read_jsonl(ROOT / "overrides.jsonl")


def nfc(text: str) -> str:
    """The site orders some diacritics unlike a typed literal; compare in one order."""
    return unicodedata.normalize("NFC", text)


def html(n: int, book: int = 1681) -> str:
    return gzip.decompress((FIXTURES / f"{book}-{n}.html.gz").read_bytes()).decode("utf-8")


def narrator_html(narrator_id: str) -> str:
    return gzip.decompress((FIXTURES / f"narrator-{narrator_id}.html.gz").read_bytes()).decode("utf-8")


def page(n: int, book: int = 1681) -> dict:
    return parse_page(html(n, book), book, n)


def fake_page(body: str, page_id: int = 1, links=(), book_id: int = 1681) -> dict:
    """A parsed page around `body`; each (id, text) in links is found in the body, left to right."""
    spans, at = [], 0
    for narrator_id, text in links:
        start = body.index(text, at)
        at = start + len(text)
        spans.append({"id": narrator_id, "start": start, "end": at})
    return {
        "book_id": book_id, "page_id": page_id, "printed_page": "1", "part": "1", "path": [],
        "special_number": None, "next_page_id": None, "body": body, "footnotes": "",
        "links": spans, "page_marks": [], "quoted": [],
    }
