"""The printed numbers that open a piece of text in a hadith book."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

N = "[٠-٩]{1,4}"
SEVERAL = rf"{N}(?:\s*/\s*{N})*"  # `1697/ 1698`: one mark prints more than one
# Sahih Muslim: `16 - (15)`, the entry's number in its kitab, then the hadith number, which
# may carry a meem: `16 - (15 م 2)`.
TWO_NUMBERS = re.compile(rf"(?<![^\s])({SEVERAL})\s*[-–]\s*\(\s*({SEVERAL})(?:\s*(م)\s*({N})?)?\s*\)\s*[،,]?")
# Sahih Muslim: `(3008)` alone, opening a line where the next number starts. Footnote marks
# are one digit and stand inside a line.
BARE = re.compile(r"(?m)^[^\S\n]*(\([^\S\n]*([٠-٩]{3,4})[^\S\n]*\))")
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
    local_end: int | None = None  # the second one, where a mark prints `106/ 107`


def strip_marks(text: str) -> tuple[str, list[int]]:
    """The text without diacritics, and where each kept character was."""
    offsets = [i for i, c in enumerate(text) if unicodedata.category(c) != "Mn"]
    return "".join(text[i] for i in offsets), offsets


def find_markers(text: str) -> list[Marker]:
    bare, offsets = strip_marks(text)

    def marker(match, numbers, sub=None, local=None, local_end=None, group=0):
        start, end = match.span(group)
        return Marker(offsets[start], offsets[end - 1] + 1, numbers, sub, local, local_end)

    def read(digits):
        return tuple(int(x) for x in re.findall(N, digits))

    found, taken = [], []
    for m in TWO_NUMBERS.finditer(bare):
        sub = int(m[4] or 0) if m[3] else None
        local, *more = read(m[1])
        found.append(marker(m, read(m[2]), sub=sub, local=local, local_end=more[-1] if more else None))
        taken.append(m.span())
    for m in BARE.finditer(bare):
        if any(m.start(1) < end and start < m.end(1) for start, end in taken):
            continue
        found.append(marker(m, read(m[2]), group=1))
        taken.append(m.span(1))
    for m in ONE_OR_RANGE.finditer(bare):
        if any(m.start() < end and start < m.end() for start, end in taken):
            continue
        sub = None
        if m[2]:
            digits = re.search(N, m[2])
            sub = int(digits[0]) if digits else 0
        found.append(marker(m, read(m[1]), sub=sub))
    return sorted(found, key=lambda x: x.start)
