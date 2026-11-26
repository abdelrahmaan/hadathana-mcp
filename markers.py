"""The printed numbers that open a piece of text in a hadith book."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

N = "[٠-٩]{1,4}"
# Sahih Muslim: `16 - (15)`, the entry's number in its kitab, then the hadith number, which
# may carry a meem: `16 - (15 م 2)`.
TWO_NUMBERS = re.compile(rf"(?<![^\s])({N})\s*[-–]\s*\(\s*({N})(?:\s*(م)\s*({N})?)?\s*\)\s*[،,]?")
# `299 -`, `408 - 409 -`, `62 (م 1) -`, `1390 م (3) -`.
ONE_OR_RANGE = re.compile(
    rf"(?<![^\s])({N}(?:\s*[-–]\s*{N})*)\s*(\(\s*م[^)]{{0,4}}\)|م(?:\s*\([^)]{{0,4}}\))?)?\s*[-–](?=\s)(?!\s*\[?\s*(?:باب|كتاب)\b)"  # not a numbered chapter title
    r"(?!\s*\(\s*[٠-٩م.…])"  # not the local number of a two-number form this file cannot read
)


@dataclass(frozen=True)
class Marker:
    start: int
    end: int
    numbers: tuple
    sub: int | None  # None without a meem, 0 for a bare meem, else its index
    local: int | None  # the in-kitab number of the two-number form


def strip_marks(text: str) -> tuple[str, list[int]]:
    """The text without diacritics, and where each kept character was."""
    offsets = [i for i, c in enumerate(text) if unicodedata.category(c) != "Mn"]
    return "".join(text[i] for i in offsets), offsets


def find_markers(text: str) -> list[Marker]:
    bare, offsets = strip_marks(text)

    def marker(match, numbers, sub=None, local=None):
        return Marker(offsets[match.start()], offsets[match.end() - 1] + 1, numbers, sub, local)

    found, taken = [], []
    for m in TWO_NUMBERS.finditer(bare):
        sub = int(m[4] or 0) if m[3] else None
        found.append(marker(m, (int(m[2]),), sub=sub, local=int(m[1])))
        taken.append(m.span())
    for m in ONE_OR_RANGE.finditer(bare):
        if any(m.start() < end and start < m.end() for start, end in taken):
            continue
        sub = None
        if m[2]:
            digits = re.search(N, m[2])
            sub = int(digits[0]) if digits else 0
        found.append(marker(m, tuple(int(x) for x in re.findall(N, m[1])), sub=sub))
    return sorted(found, key=lambda x: x.start)
