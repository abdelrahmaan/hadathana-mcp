"""The two name forms the existing narrator data carries.

`clean` and `plain` are clean_name_in_chain and strip_tashkeel from hadathna_backend_app,
mongo_migration/processed_bukhari_podia/preprocess.py (commit 0a3a651). `clean` also drops
what Shamela puts inside a link: printed-page marks and the quotation marks.
"""
from __future__ import annotations

import re

from parse import PAGE_MARK

_TASHKEEL = re.compile(
    r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06DC\u06DF-\u06E4\u06E7\u06E8\u06EA-\u06ED]"
)
_SCRAPE_GLYPHS = re.compile(r"[☺♦♣♠☻╡√~•|{}\[\]]")
_TATWEEL = re.compile(r"\u0640+")
_CHAIN_NUM = re.compile(r"\s*\(\s*\d+\s*\)\s*")
_QUOTES = re.compile(r"[«»]")


def clean(name: str) -> str:
    name = _QUOTES.sub(" ", PAGE_MARK.sub(" ", name))
    name = _TATWEEL.sub("", _SCRAPE_GLYPHS.sub("", _CHAIN_NUM.sub("", name)))
    return " ".join(name.split()).strip(" ،,.:؛")


def plain(name: str) -> str:
    return _TASHKEEL.sub("", name)
