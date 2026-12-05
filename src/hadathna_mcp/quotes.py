"""Finding a quoted phrase in a hadith's sanad or matn, letter for letter.

The comparison ignores what the API's phrase search ignores (its
normalize_for_search: tatweel, أ/إ/آ, ؤ, ئ, the tashkeel, ة/ه and ى/ي), plus every
other combining mark (the dagger alif, which the API's search also ignores),
ٱ for ا, and punctuation and spacing. Words stay words: a quote matches whole
words only, so «نوى» is not found inside «ينوى».
"""

import unicodedata

FOLD = str.maketrans(
    {"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ؤ": "و", "ئ": "ي", "ة": "ه", "ى": "ي"}
)
TATWEEL = "ـ"
CONTEXT = 80
ELLIPSIS = "…"
# What ends a sentence or a quoted saying: after these the quote is not cut short.
SENTENCE_END = ".؟?!»"


def is_mark(char: str) -> bool:
    """A character the comparison drops: tatweel or a combining mark (tashkeel)."""
    return char == TATWEEL or unicodedata.category(char) == "Mn"


def fold(text: str) -> tuple[str, list[int]]:
    """`text` as the comparison reads it, and where each of its characters came from.

    Letters and digits are kept, folded; tatweel and combining marks are dropped;
    each run of anything else (spaces, punctuation) becomes one space, with none at
    either end. positions[i] is the index in `text` of the folded character i.
    """
    chars: list[str] = []
    positions: list[int] = []
    for index, char in enumerate(text):
        if is_mark(char):
            continue
        if char.isalnum():
            chars.append(char.translate(FOLD))
            positions.append(index)
        elif chars and chars[-1] != " ":
            chars.append(" ")
            positions.append(index)
    if chars and chars[-1] == " ":
        chars.pop()
        positions.pop()
    return "".join(chars), positions


def find(quote: str, text: str) -> tuple[int, int] | None:
    """Where the folded `quote` first occurs in `text`, as whole words: (start, end).

    The span is in `text`'s own indices and ends after the last letter's marks.
    """
    folded, positions = fold(text)
    at = f" {folded} ".find(f" {quote} ")
    if not quote or at < 0:
        return None
    start = positions[at]
    end = positions[at + len(quote) - 1] + 1
    while end < len(text) and is_mark(text[end]):
        end += 1
    return start, end


def continues(text: str, end: int) -> bool:
    """True when the sentence goes on after `end`: more than its end follows."""
    rest = text[end:].lstrip()
    return bool(rest) and rest[0] not in SENTENCE_END


def context(text: str, start: int, end: int) -> tuple[str, str]:
    """Up to CONTEXT characters on each side of a span, with … where text was cut."""
    before = text[max(0, start - CONTEXT) : start]
    after = text[end : end + CONTEXT]
    if start > CONTEXT:
        before = ELLIPSIS + before
    if end + CONTEXT < len(text):
        after += ELLIPSIS
    return before, after
