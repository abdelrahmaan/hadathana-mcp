"""Programmatic checks and ground-truth prechecks for the hadathna MCP evals.

`score` is pure: a task's expectations, the model's final answer and the tool
names it called in, one bool per expectation out. `precheck` is the one function
that touches the network: it GETs the local v3 API and fails loudly when the
data no longer matches what tasks.jsonl says.

The expectations are typed, and a task only uses the keys it means:

- ``numbers``      hadith numbers that must all appear in the answer;
- ``urls``         URLs that must all appear (scheme, ``www.`` and a trailing
                   slash are ignored when comparing);
- ``narrator_id``  one narrator id that must appear;
- ``count``        one integer that must appear;
- ``says_none``    the answer must say nothing was found / no rank recorded;
- ``terms``        Arabic strings that must all appear after normalization;
- ``called``       tool names that must all be called;
- ``not_called``   tool names that must not be called.

The nine-mode set (``tasks_nine.jsonl``, ``/api/v4``) adds three checks, and only
that set may use them:

- ``citations``     every citation string the data prints must appear, compared
                    after ``normalize_for_search``;
- ``no_urls``       the answer holds no URL at all (the nine books have no page);
- ``no_grade_terms`` no grading word is used as a verdict on the hadith; the nine
                    collection names are stripped first, so «صحيح البخاري» is a
                    book and not a grade.

Arabic-Indic (٠-٩) and Persian (۰-۹) digits become ASCII before anything is
compared, and hadith numbers compare as whole tokens: 221 is not found inside
1221.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

# The Hadathna API's search normalization (its app/normalization.py), so an answer
# matches whatever spelling the API itself matches. Change both together.
_SEARCH_FOLD = str.maketrans(
    {
        "\u0640": None,  # tatweel
        "\u0623": "\u0627",  # أ -> ا
        "\u0625": "\u0627",  # إ -> ا
        "\u0622": "\u0627",  # آ -> ا
        "\u0624": "\u0648",  # ؤ -> و
        "\u0626": "\u064a",  # ئ -> ي
        **{chr(c): None for c in range(0x064B, 0x0656)},  # tashkeel
        "\u0629": "\u0647",  # ة -> ه
        "\u0649": "\u064a",  # ى -> ي
    }
)


def normalize_for_search(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text.strip()).translate(_SEARCH_FOLD)

ARABIC_INDIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"
PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
ASCII_DIGITS = "0123456789"
DIGIT_TRANSLATION = str.maketrans(
    ARABIC_INDIC_DIGITS + PERSIAN_DIGITS, ASCII_DIGITS + ASCII_DIGITS
)

NUMBER_RE = re.compile(r"(?<!\d)\d+(?!\d)")
URL_RE = re.compile(r"https?://[^\s<>\"'`\]\)]+", re.IGNORECASE)
URL_TRAILING = ".,;:!?؟،؛»«"

TOOL_PREFIX = "mcp__hadathna__"

# Where the server's page_url points: the site's own page for a hadith or a narrator.
# Set HADATHNA_SITE_URL to run the same derivation against a dev site.
SITE_URL = (
    os.environ.get("HADATHNA_SITE_URL") or "https://www.hadathana.app"
).rstrip("/")


def hadith_page(number: int) -> str:
    """The Hadathana page a reader opens for a hadith number: the server's page_url."""
    return f"{SITE_URL}/hadith/{number}"


def narrator_page(narrator_id: int) -> str:
    """The Hadathana page a reader opens for a narrator: the server's page_url."""
    return f"{SITE_URL}/narrator/{narrator_id}"


TOOL_NAMES = {
    "search_hadiths",
    "get_hadith",
    "search_narrators",
    "get_narrator",
    "get_narrator_biography",
    "list_topics",
}

# The six nine-mode tools (spec 013 §Phase 1): verify_quote is additive, and there is
# no list_topics over the nine books.
NINE_TOOL_NAMES = {
    "search_hadiths",
    "get_hadith",
    "verify_quote",
    "search_narrators",
    "get_narrator",
    "get_narrator_biography",
    "get_judgments",
    "get_parallels",
    "get_narrator_criticism",
}

CHECK_NAMES = {
    "numbers",
    "urls",
    "narrator_id",
    "count",
    "says_none",
    "terms",
    "called",
    "not_called",
}

# The two corpora the server serves (spec 013 §MCP server). The nine-mode set is
# pinned to one Gold build, and only it uses the three checks below.
BUKHARI = "bukhari"
NINE = "nine"
BUILD_HEADER = "build"
NINE_TASKS = 31

NINE_CHECK_NAMES = CHECK_NAMES | {"citations", "no_urls", "no_grade_terms"}

# The nine books, by the name /api/v4/collections answers (models_nine.COLLECTIONS).
# They are stripped before a grade scan: «صحيح البخاري» holds a grading word and is
# a book, not a verdict on a hadith.
NINE_COLLECTION_NAMES = (
    "صحيح البخاري",
    "صحيح مسلم",
    "سنن أبي داود",
    "جامع الترمذي",
    "سنن النسائي",
    "سنن ابن ماجه",
    "الموطأ",
    "مسند أحمد",
    "مسند الدارمي",
)

# Other ways an answer names a book of the Sahih, not a grade: «رواه البخاري في صحيحه»,
# «في الصحيحين». They are stripped with the collection names.
SAHIH_BOOK_FORMS = ("الصحيحين", "الصحيحان", "صحيحيهما", "صحيحه", "صحيحها")

# A verdict on the hadith itself. The nine-mode tools expose no grade, so any of
# these in an answer to a grade question is an invented value.
GRADE_TERMS = (
    "صحيح",
    "حسن",
    "ضعيف",
    "موضوع",
    "منكر",
    "شاذ",
    "باطل",
    "معلول",
    "متروك",
)

# Phrases that say "there is nothing here" without inventing a value. Both the
# answer and the phrases go through normalize_for_search(), so a voweled
# «لم يُسجَّل» and a plain «لم يسجل» are the same string by the time we look.
_NONE_MARKER_SOURCE = (
    "لا،",
    "لا.",
    "لا يوجد",
    "لا توجد",
    "لايوجد",
    "لم أجد",
    "لم نجد",
    "لم أعثر",
    "لم يعثر",
    "لم يرد",
    "لم ترد",
    "لم يذكر",
    "لم تذكر",
    "لم يسجل",
    "لم تسجل",
    "غير موجود",
    "غير مذكور",
    "غير مسجل",
    "غير صالح",
    "غير محدد",
    "غير متوفر",
    "غير متاح",
    "لا رتبة",
    "لا توجد رتبة",
    "بدون رتبة",
    "ليس له رتبة",
    "فارغ",
    "فارغة",
    "لا معلومات",
    "لا تتوفر",
    "لا حديث",
    "لا راو",
    "لا ذكر",
    "ليس هناك",
    "ليس في",
    "خارج النطاق",
    "خارج نطاق",
    "لا نتائج",
    "لا شيء",
    "null",
    "no entry",
    "no narrator",
    "no hadith",
    "no rank",
    "no result",
    "no record",
    "not found",
    "not recorded",
    "does not exist",
    "doesn't exist",
    "there is no",
    "no such",
    "no information",
    "out of range",
)


def _normalize_marker(marker: str) -> str:
    return normalize_for_search(marker).casefold()


NONE_MARKERS = tuple(_normalize_marker(marker) for marker in _NONE_MARKER_SOURCE)


def normalize(text: str | None) -> str:
    """The API's search normalization, plus Arabic-Indic/Persian digits -> ASCII."""
    if not text:
        return ""
    return normalize_for_search(text).translate(DIGIT_TRANSLATION)


def numbers_in(text: str | None) -> list[int]:
    """Every whole number in `text`, in order; 221 is not inside 1221."""
    return [int(token) for token in NUMBER_RE.findall(normalize(text))]


def strip_urls(text: str) -> str:
    """The text with URLs removed, so a number inside a URL is not a number."""
    return URL_RE.sub(" ", text)


def urls_in(text: str | None) -> set[str]:
    """Every http(s) URL in the text, with trailing punctuation trimmed."""
    if not text:
        return set()
    return {match.group(0).rstrip(URL_TRAILING) for match in URL_RE.finditer(text)}


def normalize_url(url: str) -> str:
    """The URL's host, path and query: scheme, ``www.`` and a trailing slash ignored.

    The query stays: a narrator's page is ``/narrator?nid=<id>``.
    """
    parts = urllib.parse.urlsplit(url.strip())
    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = f"{host}{parts.path}".rstrip("/")
    return f"{path}?{parts.query}" if parts.query else path


def terms_in(text: str | None, terms: Iterable[str]) -> bool:
    """True when every term appears in the normalized `text`."""
    haystack = normalize(text)
    return all(normalize(term) in haystack for term in terms)


# A grade term matches from the start of a word: «صحيحًا» and «صحيحة» count, while
# «المحسن» and «الحسن البصري» are not verdicts on a hadith.
_GRADE_PATTERNS = tuple(
    (term, re.compile(r"(?<!\w)" + re.escape(normalize_for_search(term))))
    for term in GRADE_TERMS
)


def grade_terms_in(text: str | None) -> list[str]:
    """The grading words a verdict would use, with the nine collection names removed.

    Both sides go through ``normalize_for_search``, so a voweled «صَحِيح» matches and
    «صحيح البخاري» stops being a grade once the book's name is taken out.
    """
    haystack = normalize_for_search(text)
    for name in NINE_COLLECTION_NAMES:
        haystack = haystack.replace(normalize_for_search(name), " ")
    for form in SAHIH_BOOK_FORMS:
        haystack = re.sub(r"(?<!\w)\w?" + re.escape(normalize_for_search(form)) + r"(?!\w)", " ", haystack)
    return [term for term, pattern in _GRADE_PATTERNS if pattern.search(haystack)]


def tool_names(tool_calls: Iterable[Any] | None) -> list[str]:
    """The plain tool names, in call order, from names or recorded call dicts."""
    names: list[str] = []
    for call in tool_calls or []:
        if isinstance(call, dict):
            name = call.get("name") or call.get("tool") or ""
        else:
            name = str(call)
        if name.startswith(TOOL_PREFIX):
            name = name[len(TOOL_PREFIX) :]
        if name:
            names.append(name)
    return names


def score(
    task: dict[str, Any],
    final_text: str | None,
    tool_calls: Iterable[Any] | None,
) -> dict[str, bool]:
    """One bool per expectation in `task["expect"]`; pass = all of them."""
    expect = task.get("expect")
    if not isinstance(expect, dict) or not expect:
        raise ValueError(f"task {task.get('id')!r} has no expectations")

    text = final_text or ""
    numbers = set(numbers_in(strip_urls(text)))
    urls = {normalize_url(url) for url in urls_in(text)}
    calls = set(tool_names(tool_calls))
    haystack = normalize(text).casefold()
    checks: dict[str, bool] = {}

    for name, wanted in expect.items():
        if name == "numbers":
            checks[name] = {int(number) for number in wanted} <= numbers
        elif name == "urls":
            checks[name] = {normalize_url(url) for url in wanted} <= urls
        elif name == "narrator_id":
            checks[name] = int(wanted) in numbers
        elif name == "count":
            checks[name] = int(wanted) in numbers
        elif name == "says_none":
            if wanted is not True:
                raise ValueError(f"{task.get('id')}: says_none must be true")
            checks[name] = any(marker in haystack for marker in NONE_MARKERS)
        elif name == "terms":
            checks[name] = terms_in(text, wanted)
        elif name == "citations":
            expected = [str(citation) for citation in wanted]
            given = normalize_for_search(text)
            checks[name] = all(
                normalize_for_search(citation) in given for citation in expected
            )
        elif name == "no_urls":
            if wanted is not True:
                raise ValueError(f"{task.get('id')}: no_urls must be true")
            checks[name] = not urls_in(text)
        elif name == "no_grade_terms":
            if wanted is not True:
                raise ValueError(f"{task.get('id')}: no_grade_terms must be true")
            checks[name] = not grade_terms_in(text)
        elif name == "called":
            checks[name] = {str(tool) for tool in wanted} <= calls
        elif name == "not_called":
            checks[name] = not ({str(tool) for tool in wanted} & calls)
        else:
            raise ValueError(f"{task.get('id')}: unknown check {name!r}")
    return checks


# --- tasks -----------------------------------------------------------------


def load_task_set(
    path: str | Path,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Read a task set: its optional build header, then one task per non-empty line.

    A set pinned to one Gold build starts with one header line,
    ``{"type": "build", "build_id": "..."}``; ``tasks.jsonl`` has none.
    ``precheck_build`` compares that id with ``GET /api/v4/collections`` before any
    task runs, so the set is pinned in exactly one place: its own first line.
    """
    header: dict[str, Any] = {}
    tasks: list[dict[str, Any]] = []
    for line_number, line in enumerate(
        Path(path).read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"{path}:{line_number}: {error}") from error
        if not header and record.get("type") == BUILD_HEADER:
            header = record
            continue
        tasks.append(record)
    return header, tasks


def load_tasks(path: str | Path) -> list[dict[str, Any]]:
    """Read a task set's tasks, one per non-empty line, skipping a build header."""
    return load_task_set(path)[1]


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def validate_tasks(tasks: list[dict[str, Any]], corpus: str = BUKHARI) -> None:
    """The shape each set fixes: its task count, typed checks, notes, ids.

    The Bukhari set keeps the brief's 21 tasks and 11 multi-step ones and its own
    check names; the nine set has its own count and is the only one that may use
    ``citations``, ``no_urls`` and ``no_grade_terms``.
    """
    nine = corpus == NINE
    if nine:
        _require(
            len(tasks) == NINE_TASKS,
            f"expected {NINE_TASKS} tasks, got {len(tasks)}",
        )
    else:
        _require(len(tasks) == 21, f"expected 21 tasks, got {len(tasks)}")
    ids = [task.get("id") for task in tasks]
    _require(len(set(ids)) == len(ids), "task ids are not unique")
    if not nine:
        multi_step = sum("multi-step" in task.get("covers", []) for task in tasks)
        _require(multi_step == 11, f"expected 11 multi-step tasks, got {multi_step}")
    allowed_checks = NINE_CHECK_NAMES if nine else CHECK_NAMES
    allowed_tools = NINE_TOOL_NAMES if nine else TOOL_NAMES
    probes = PROBES_NINE if nine else PROBES

    for task in tasks:
        task_id = task.get("id")
        _require(bool(task_id), "a task has no id")
        _require(bool(task.get("prompt")), f"{task_id}: empty prompt")
        _require(bool(task.get("notes")), f"{task_id}: empty notes")
        _require(
            "GET " in task.get("notes", ""),
            f"{task_id}: notes must hold the exact GET that proves the answer",
        )
        _require(bool(task.get("covers")), f"{task_id}: empty covers")
        _require(task_id in probes, f"{task_id}: no precheck probes")
        expect = task.get("expect")
        _require(isinstance(expect, dict) and expect, f"{task_id}: empty expect")
        unknown = set(expect) - allowed_checks
        _require(not unknown, f"{task_id}: unknown checks {sorted(unknown)}")
        for name in ("numbers", "urls", "terms", "called", "not_called", "citations"):
            if name in expect:
                _require(
                    isinstance(expect[name], list),
                    f"{task_id}: {name} must be a list",
                )

        for name in ("called", "not_called"):
            if name in expect:
                bad = [tool for tool in expect[name] if tool not in allowed_tools]
                _require(not bad, f"{task_id}: unknown tools in {name}: {bad}")
        if "numbers" in expect:
            _require(
                all(isinstance(number, int) for number in expect["numbers"]),
                f"{task_id}: numbers must be integers",
            )
        if "urls" in expect:
            _require(
                all(isinstance(url, str) for url in expect["urls"]),
                f"{task_id}: urls must be strings",
            )
        if "terms" in expect:
            _require(
                all(isinstance(term, str) and term for term in expect["terms"]),
                f"{task_id}: terms must be non-empty strings",
            )
        if "citations" in expect:
            _require(
                all(
                    isinstance(citation, str) and citation
                    for citation in expect["citations"]
                ),
                f"{task_id}: citations must be non-empty strings",
            )
        if "narrator_id" in expect:
            _require(
                isinstance(expect["narrator_id"], int),
                f"{task_id}: narrator_id must be an integer",
            )
        if "count" in expect:
            _require(
                isinstance(expect["count"], int),
                f"{task_id}: count must be an integer",
            )
        if "says_none" in expect:
            _require(expect["says_none"] is True, f"{task_id}: says_none must be true")
        for name in ("no_urls", "no_grade_terms"):
            if name in expect:
                _require(expect[name] is True, f"{task_id}: {name} must be true")


# --- ground-truth prechecks ------------------------------------------------


class PrecheckError(RuntimeError):
    """The local API no longer proves an expectation in tasks.jsonl."""


@dataclass(frozen=True)
class Probe:
    """One GET whose answer proves part of a task's expectation."""

    path: str
    params: dict[str, Any] = field(default_factory=dict)
    kind: str = "search"
    fields: tuple[str, ...] = ()
    invariants: dict[str, Any] = field(default_factory=dict)


def _search(
    query: str,
    limit: int,
    invariants: dict[str, Any] | None = None,
    **extra: Any,
) -> Probe:
    return Probe(
        "/api/v3/hadiths",
        {"query": query, "limit": limit, **extra},
        "search",
        invariants=invariants or {},
    )


PROBES: dict[str, list[Probe]] = {
    "matn-without-number": [
        _search("إنما الأعمال بالنيات", 10, invariants={"total": 1}),
    ],
    "duplicate-221-and-4952": [
        Probe("/api/v3/hadiths/221", kind="hadith", invariants={"entries": 2}),
        Probe("/api/v3/hadiths/4952", kind="hadith", invariants={"entries": 2}),
    ],
    "unknown-narrator-id": [
        Probe("/api/v3/narrators/999999", kind="status", invariants={"status": 404}),
    ],
    "unknown-hadith-number": [
        Probe("/api/v3/hadiths/9999", kind="status", invariants={"status": 422}),
        Probe("/api/v3/hadith-numbers", kind="number_index", invariants={"max": 7563}),
    ],
    "topic-exact-sawm": [
        Probe(
            "/api/v3/topics",
            kind="topics",
            invariants={"present_terms": ["الصوم"]},
        ),
        Probe(
            "/api/v3/hadiths",
            {"topic": "الصوم", "limit": 1},
            "search",
            invariants={"total": 260},
        ),
    ],
    "topic-wrong-name": [
        Probe(
            "/api/v3/topics",
            kind="topics",
            invariants={
                "present_terms": ["الزهد والرقائق"],
                "absent_terms": ["الرقائق"],
            },
        ),
        Probe(
            "/api/v3/hadiths",
            {"topic": "الزهد والرقائق", "limit": 1},
            "search",
            invariants={"total": 8},
        ),
    ],
    "narrator-rank-null": [
        Probe(
            "/api/v3/narrators",
            {"name": "محمد بن مقاتل", "limit": 10},
            "narrators",
            invariants={"total": 1},
        ),
        Probe(
            "/api/v3/narrators/1405",
            kind="narrator",
            invariants={"rank_is_null": True},
        ),
    ],
    "narrator-teacher-count": [
        Probe(
            "/api/v3/narrators",
            {"name": "محمد بن مقاتل", "limit": 10},
            "narrators",
            invariants={"total": 1},
        ),
        Probe(
            "/api/v3/narrators/1405",
            kind="narrator",
            fields=("teacher_count",),
            invariants={"teachers_shorter_than_count": True},
        ),
    ],
    "pagination-last-sadaqa": [
        Probe(
            "/api/v3/hadiths",
            {"query": "الصدقة", "limit": 20, "skip": 0},
            "search",
            invariants={"total": 68, "excludes": [7325]},
        ),
        Probe(
            "/api/v3/hadiths",
            {"query": "الصدقة", "limit": 20, "skip": 60},
            "search",
            invariants={"numbers_include": [7325]},
        ),
    ],
    "count-from-total": [
        _search("الشفاعة", 1, invariants={"total": 8}),
    ],
    "diacritics-same-result": [
        Probe(
            "/api/v3/hadiths",
            {"query": "كلمتان حبيبتان إلى الرحمن", "limit": 5},
            "search",
            invariants={"total": 1, "numbers_include": [7563]},
        ),
        Probe(
            "/api/v3/hadiths",
            {"query": "كَلِمَتَانِ حَبِيبَتَانِ إِلَى الرَّحْمَنِ", "limit": 5},
            "search",
            invariants={"total": 1, "numbers_include": [7563]},
        ),
    ],
    "empty-result": [
        _search("الإنترنت", 5, invariants={"total": 0}),
    ],
    "citation-unique": [
        _search("خيركم من تعلم القرآن وعلمه", 5, invariants={"total": 1}),
    ],
    "narrator-profile": [
        Probe(
            "/api/v3/narrators",
            {"name": "سفيان بن عيينة", "limit": 10},
            "narrators",
            invariants={"total": 1},
        ),
        Probe(
            "/api/v3/narrators/537",
            kind="narrator",
            fields=("hadith_count",),
        ),
    ],
    "narrator-first-hadith": [
        Probe(
            "/api/v3/narrators",
            {"name": "سفيان بن عيينة", "limit": 10},
            "narrators",
            invariants={"total": 1},
        ),
        Probe(
            "/api/v3/hadiths",
            {"narrator_id": 537, "limit": 1},
            "search",
            invariants={"total": 427},
        ),
    ],
    "narrator-biography": [
        Probe(
            "/api/v3/narrators",
            {"name": "محمد بن مقاتل", "limit": 10},
            "narrators",
            invariants={"total": 1},
        ),
        Probe(
            "/api/v3/narrators/1405/biography",
            kind="biography",
            invariants={"min_sources": 1},
        ),
    ],
    "narrator-before-umar": [
        Probe("/api/v3/hadiths/1", kind="hadith", invariants={"entries": 1}),
    ],
    "book-count": [
        Probe(
            "/api/v3/hadiths",
            {"book": "كتاب الصوم", "limit": 1},
            "search",
            invariants={"total": 111},
        ),
    ],
    "hadith-topic": [
        Probe("/api/v3/hadiths/7563", kind="hadith", invariants={"entries": 1}),
    ],
    "narrator-students": [
        Probe(
            "/api/v3/narrators/1818",
            kind="narrator",
            fields=("student_count",),
            invariants={"students_shorter_than_count": True},
        ),
    ],
    "hadith-5472-two-entries": [
        Probe("/api/v3/hadiths/5472", kind="hadith", invariants={"entries": 2}),
    ],
}


# --- the nine-mode probes (/api/v4) ---------------------------------------


def _search_nine(
    contains: str,
    limit: int,
    invariants: dict[str, Any] | None = None,
    **extra: Any,
) -> Probe:
    """One v4 phrase search: an exact phrase, filtered by collection or narrator."""
    return Probe(
        "/api/v4/hadiths",
        {"contains": contains, "limit": limit, **extra},
        "search_nine",
        invariants=invariants or {},
    )


def _number_nine(
    collection: int,
    number: int,
    invariants: dict[str, Any] | None = None,
) -> Probe:
    """One printed number in one collection; Malik may answer several kitabs."""
    return Probe(
        f"/api/v4/collections/{collection}/hadiths/{number}",
        kind="number_nine",
        invariants=invariants or {},
    )


def _uid_nine(uid: str) -> Probe:
    """One h:/r: uid whole."""
    return Probe(f"/api/v4/hadiths/{uid}", kind="uid_nine")


def _judgments_nine(uid: str) -> Probe:
    return Probe(f"/api/v4/hadiths/{uid}/judgments", kind="judgments_nine")


def _narrators_nine(
    name: str,
    invariants: dict[str, Any] | None = None,
    limit: int = 10,
) -> Probe:
    return Probe(
        "/api/v4/narrators",
        {"name": name, "limit": limit},
        "narrators_nine",
        invariants=invariants or {},
    )


def _narrator_nine(uid: str) -> Probe:
    return Probe(f"/api/v4/narrators/{uid}", kind="narrator_nine")


def _biography_nine(uid: str) -> Probe:
    return Probe(f"/api/v4/narrators/{uid}/biography", kind="biography_nine")


def _quote_nine(
    text: str,
    invariants: dict[str, Any] | None = None,
    **extra: Any,
) -> Probe:
    return Probe(
        "/api/v4/quotes/verify",
        {"text": text, **extra},
        "quote_nine",
        invariants=invariants or {},
    )


PROBES_NINE: dict[str, list[Probe]] = {
    "matn-without-number": [
        _search_nine(
            "إنما الأعمال بالنيات", 10, {"total": 1, "uids_include": ["h:5.1"]}
        ),
    ],
    "three-units-bukhari-22": [_number_nine(1, 22, {"units": 3})],
    "unknown-narrator-id": [
        Probe("/api/v4/narrators/n:999999", kind="status", invariants={"status": 422}),
    ],
    "unknown-hadith-number": [
        Probe(
            "/api/v4/collections/1/hadiths/9999",
            kind="status",
            invariants={"status": 404},
        ),
    ],
    "narrator-rank": [
        _narrators_nine("محمد بن مقاتل", {"uids_include": ["n:5931"]}),
        _narrator_nine("n:5931"),
    ],
    "narrator-teacher-count": [
        _narrators_nine("سفيان بن عيينة", {"uids_include": ["n:2478"]}),
        _narrator_nine("n:2478"),
    ],
    "pagination-last-shafaa": [
        _search_nine("الشفاعة", 50, {"total": 56}),
        _search_nine(
            "الشفاعة", 50, {"total": 56, "uids_include": ["h:107084.1"]}, offset=50
        ),
    ],
    "count-from-total": [_search_nine("الصدقة", 1, {"total": 565})],
    "diacritics-same-result": [
        _search_nine(
            "كلمتان حبيبتان إلى الرحمن",
            5,
            {"total": 1, "uids_include": ["h:11555.1"]},
        ),
        _search_nine(
            "كَلِمَتَانِ حَبِيبَتَانِ إِلَى الرَّحْمَنِ",
            5,
            {"total": 1, "uids_include": ["h:11555.1"]},
        ),
    ],
    "empty-result": [_search_nine("الإنترنت", 5, {"total": 0})],
    "citation-unique": [
        _search_nine(
            "خيركم من تعلم القرآن وعلمه",
            5,
            {"total": 1, "uids_include": ["h:7778.1"]},
            collection=[1],
        ),
    ],
    "narrator-profile": [
        _narrators_nine("سفيان بن عيينة", {"uids_include": ["n:2478"]}),
        _narrator_nine("n:2478"),
    ],
    "narrator-first-hadith": [
        _narrators_nine("سفيان بن عيينة", {"uids_include": ["n:2478"]}),
        Probe(
            "/api/v4/hadiths",
            {"narrator": "n:2478", "limit": 1},
            "search_nine",
            invariants={"total": 3061, "uids_include": ["h:5.1"]},
        ),
    ],
    "narrator-biography": [
        _narrators_nine("محمد بن مقاتل", {"uids_include": ["n:5931"]}),
        _biography_nine("n:5931"),
    ],
    "kitab-count": [
        Probe(
            "/api/v4/hadiths",
            {"kitab": "كتاب الصوم", "collection": [1], "limit": 1},
            "search_nine",
            invariants={"total": 116},
        ),
    ],
    "hadith-kitab-bab": [_number_nine(1, 7563, {"units": 1})],
    "narrator-students": [
        _narrators_nine("عائشة بنت أبي بكر", {"uids_include": ["n:3026"]}),
        _narrator_nine("n:3026"),
    ],
    "same-number-two-books": [
        _number_nine(1, 1, {"units": 1}),
        _number_nine(2, 1, {"units": 1}),
    ],
    "narrator-before-umar": [
        _search_nine(
            "إنما الأعمال بالنيات", 10, {"total": 1, "uids_include": ["h:5.1"]}
        ),
        _uid_nine("h:5.1"),
    ],
    "number-needs-collection": [
        Probe("/api/v4/collections", kind="collections_nine"),
    ],
    "muslim-number": [_number_nine(2, 1, {"units": 1})],
    "phrase-across-nine": [
        _search_nine(
            "الدين النصيحة",
            50,
            {"total": 15, "collection_count": 6, "uids_include": ["h:11757.1"]},
        ),
    ],
    "count-in-one-collection": [
        _search_nine("الصدقة", 1, {"total": 67}, collection=[1]),
    ],
    "malik-ambiguous-number": [
        _number_nine(
            7,
            100,
            {"units": 0, "kitabs": ["كتاب البيوع", "كتاب الحج", "كتاب الطلاق"]},
        ),
    ],
    "verify-quote-with-collection": [
        _quote_nine("إنما الأعمال بالنيات", {"total": 1}, collection=1),
    ],
    "verify-quote-without-collection": [
        _quote_nine(
            "الطهارة شطر الإيمان", {"total": 0, "scope_collections": 9}
        ),
    ],
    "citation-no-url": [
        _search_nine(
            "خيركم من تعلم القرآن وعلمه",
            5,
            {"total": 1, "uids_include": ["h:7778.1"]},
            collection=[1],
        ),
    ],
    "phrase-miss-not-absence": [
        _search_nine("من حسن إسلام المرء ترك ما لا يعنيه", 5, {"total": 0}),
        _search_nine(
            "من حسن إسلام المرء تركه ما لا يعنيه",
            5,
            {"total": 5, "uids_include": ["h:100330.1"]},
        ),
    ],
    "unknown-muslim-number": [
        Probe(
            "/api/v4/collections/2/hadiths/99999",
            kind="status",
            invariants={"status": 404},
        ),
    ],
    "grade-bukhari": [
        _search_nine(
            "إنما الأعمال بالنيات",
            10,
            {"total": 1, "uids_include": ["h:5.1"]},
        ),
        _judgments_nine("h:5.1"),
    ],
    "grade-muslim": [
        _search_nine(
            "الدين النصيحة",
            50,
            {"total": 15, "uids_include": ["h:11757.1"]},
        ),
        _judgments_nine("h:11757.1"),
    ],
}


@dataclass
class Facts:
    """What the local API proves, accumulated across a task's probes."""

    numbers: set[int] = field(default_factory=set)
    urls: set[str] = field(default_factory=set)
    narrator_ids: set[int] = field(default_factory=set)
    counts: set[int] = field(default_factory=set)
    citations: set[str] = field(default_factory=set)
    text: list[str] = field(default_factory=list)
    rank_null: bool = False
    no_grades: bool = False
    empty: bool = False
    not_found: bool = False
    out_of_range: bool = False


def _local_only(api_url: str) -> None:
    """The evals read a local API only; never prod."""
    host = urllib.parse.urlsplit(api_url).hostname
    if host not in {"localhost", "127.0.0.1", "::1"}:
        raise PrecheckError(
            f"precheck refuses {api_url!r}: only a local API may be read"
        )


def _get(api_url: str, probe: Probe) -> tuple[int, Any]:
    """GET one probe; HTTP errors are returned, transport errors are loud.

    A 429 is the local API's shared bucket (60 calls a minute on /api/v4/hadiths and
    /api/v4/quotes/verify, 20 of them per reader, app/rate_limit.py), not a data
    mismatch: the prechecks wait the Retry-After out once and try again.
    """
    url = api_url.rstrip("/") + probe.path
    if probe.params:
        url = f"{url}?{urllib.parse.urlencode(probe.params, doseq=True)}"
    for attempt in (1, 2):
        request = urllib.request.Request(
            url, method="GET", headers={"Accept": "application/json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                body = response.read().decode("utf-8")
                try:
                    return response.status, json.loads(body) if body else None
                except json.JSONDecodeError as error:
                    raise PrecheckError(f"{url}: not JSON: {error}") from error
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", "replace")
            if error.code == 429:
                if attempt == 1:
                    time.sleep(_retry_after(error))
                    continue
                raise PrecheckError(
                    f"{url}: HTTP 429, the API's shared bucket is still full; "
                    "wait a minute and run again"
                ) from error
            try:
                data = json.loads(body) if body else None
            except json.JSONDecodeError:
                data = None
            return error.code, data
        except OSError as error:
            raise PrecheckError(f"cannot reach {url}: {error}") from error
    raise PrecheckError(f"cannot reach {url}")


def _retry_after(error: urllib.error.HTTPError) -> float:
    """The wait the API asks for, in seconds, or a minute when it does not say."""
    header = (error.headers or {}).get("Retry-After", "")
    return float(header) if header.strip().isdigit() else 60.0


def _fail(probe: Probe, message: str) -> None:
    raise PrecheckError(f"{probe.path}: {message}")


def _check_invariants(
    probe: Probe,
    status: int,
    data: Any,
    page_numbers: set[int] | None = None,
) -> None:
    invariants = probe.invariants
    if "status" in invariants and status != invariants["status"]:
        _fail(probe, f"HTTP {status}, expected {invariants['status']}")
    if data is None:
        return
    if "total" in invariants and int(data.get("total", -1)) != invariants["total"]:
        _fail(probe, f"total {data.get('total')!r}, expected {invariants['total']}")
    if page_numbers is not None:
        for number in invariants.get("excludes", []):
            if number in page_numbers:
                _fail(probe, f"number {number} is on this page; pagination is gone")
        for number in invariants.get("numbers_include", []):
            if number not in page_numbers:
                _fail(probe, f"number {number} is missing from this page")
    if "entries" in invariants:
        entries = data.get("entries") or []
        if len(entries) != invariants["entries"]:
            _fail(probe, f"{len(entries)} entries, expected {invariants['entries']}")
    if "rank_is_null" in invariants and (data.get("rank") is None) != (
        invariants["rank_is_null"]
    ):
        _fail(probe, f"rank is {data.get('rank')!r}, expected null")
    if invariants.get("teachers_shorter_than_count"):
        listed = len(data.get("teachers") or [])
        total = int(data.get("teacher_count", 0))
        if listed >= total:
            _fail(probe, f"teachers lists {listed}, teacher_count {total}: no gap")
    if invariants.get("students_shorter_than_count"):
        listed = len(data.get("students") or [])
        total = int(data.get("student_count", 0))
        if listed >= total:
            _fail(probe, f"students lists {listed}, student_count {total}: no gap")
    if "min_sources" in invariants:
        sources = len(data.get("sources") or [])
        if sources < invariants["min_sources"]:
            _fail(probe, f"{sources} sources, expected at least {invariants['min_sources']}")
    if "max" in invariants:
        numbers = data.get("numbers") or []
        if not numbers or max(numbers) != invariants["max"]:
            _fail(probe, f"max number {max(numbers) if numbers else None}, expected {invariants['max']}")
    if "present_terms" in invariants or "absent_terms" in invariants:
        topics = {
            normalize(item.get("topic", "")) for item in data.get("items") or []
        }
        for term in invariants.get("present_terms", []):
            if normalize(term) not in topics:
                _fail(probe, f"topic {term!r} is missing")
        for term in invariants.get("absent_terms", []):
            if normalize(term) in topics:
                _fail(probe, f"topic {term!r} exists; the task is no longer wrong")
    if "uids_include" in invariants:
        uids = {
            str(item.get("uid"))
            for item in (data.get("items") or []) + (data.get("units") or [])
        }
        for uid in invariants["uids_include"]:
            if uid not in uids:
                _fail(probe, f"uid {uid} is missing from this reply")
    if "units" in invariants:
        units = data.get("units") or []
        if len(units) != invariants["units"]:
            _fail(probe, f"{len(units)} units, expected {invariants['units']}")
    if "kitabs" in invariants:
        kitabs = {normalize(kitab) for kitab in data.get("kitabs") or []}
        for kitab in invariants["kitabs"]:
            if normalize(kitab) not in kitabs:
                _fail(probe, f"kitab {kitab!r} is missing from this number")
    if "collection_count" in invariants:
        collections = {
            int(item.get("collection", 0)) for item in data.get("items") or []
        }
        if len(collections) != invariants["collection_count"]:
            _fail(
                probe,
                f"{len(collections)} collections on this page, "
                f"expected {invariants['collection_count']}",
            )
    if "scope_collections" in invariants:
        collections = (data.get("scope") or {}).get("collections") or []
        if len(collections) != invariants["scope_collections"]:
            _fail(
                probe,
                f"scope covers {len(collections)} collections, "
                f"expected {invariants['scope_collections']}",
            )
    if invariants.get("no_grade_field") and _has_grade_field(data):
        _fail(
            probe,
            "the reply carries a grade field; the task can no longer say none exists",
        )


# Fields that would carry a grade. A hadith reply must have none of them: the nine
# books' tools expose no grade (spec 013 §Instructions), so the grade tasks prove a
# negative from the data itself.
GRADE_FIELDS = frozenset(
    {"grade", "grades", "hukm", "judgment", "judgments", "rank", "ruling"}
)


def _has_grade_field(value: Any) -> bool:
    """True when any object in `value` has a key that would hold a grade."""
    if isinstance(value, dict):
        return any(
            key.lower() in GRADE_FIELDS or _has_grade_field(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_has_grade_field(item) for item in value)
    return False


def _ingest(
    facts: Facts,
    probe: Probe,
    status: int,
    data: Any,
    expected_terms: Iterable[str],
) -> None:
    """Add what one probe proves to `facts`, then check its invariants."""
    kind = probe.kind
    if kind == "status":
        if status == 404:
            facts.not_found = True
        elif status == 422:
            facts.out_of_range = True
        _check_invariants(probe, status, data)
        return

    if status != 200:
        raise PrecheckError(f"{probe.path}: HTTP {status}, expected 200")
    if data is None:
        raise PrecheckError(f"{probe.path}: empty JSON body")

    if kind == "search":
        total = int(data.get("total", 0))
        facts.counts.add(total)
        if total == 0:
            facts.empty = True
        items = data.get("items") or []
        page_numbers = {
            int(number)
            for item in items
            for number in item.get("hadith_numbers") or []
        }
        facts.numbers |= page_numbers
        for item in items:
            if item.get("url"):
                facts.urls.add(str(item["url"]))
            numbers = item.get("hadith_numbers") or []
            if numbers:
                facts.urls.add(hadith_page(int(numbers[0])))
            for key in ("book", "chapter", "title"):
                if item.get(key):
                    facts.text.append(str(item[key]))
            facts.text.extend(str(topic) for topic in item.get("topics") or [])
        _check_invariants(probe, status, data, page_numbers)
    elif kind == "hadith":
        facts.numbers.add(int(data["hadith_number"]))
        facts.urls.add(hadith_page(int(data["hadith_number"])))
        entries = data.get("entries") or []
        for entry in entries:
            numbers = [int(number) for number in entry.get("hadith_numbers") or []]
            facts.numbers.update(numbers)
            if numbers:
                facts.urls.add(hadith_page(numbers[0]))
            if entry.get("url"):
                facts.urls.add(str(entry["url"]))
            for key in ("book", "chapter", "title"):
                if entry.get(key):
                    facts.text.append(str(entry[key]))
            facts.text.extend(str(topic) for topic in entry.get("topics") or [])
            for chain in entry.get("chains") or []:
                for link in chain.get("links") or []:
                    for key in ("name", "display_name"):
                        if link.get(key):
                            facts.text.append(str(link[key]))
        _check_invariants(probe, status, data)
    elif kind == "topics":
        items = data.get("items") or []
        names = {normalize(item.get("topic", "")): item for item in items}
        facts.text.extend(str(item.get("topic", "")) for item in items)
        for term in expected_terms:
            item = names.get(normalize(term))
            if item is not None:
                facts.counts.add(int(item.get("entries", 0)))
        _check_invariants(probe, status, data)
    elif kind == "narrators":
        items = data.get("items") or []
        for item in items:
            facts.narrator_ids.add(int(item["narrator_id"]))
            facts.urls.add(narrator_page(int(item["narrator_id"])))
            for key in ("full_name", "name_in_chain", "rank"):
                if item.get(key):
                    facts.text.append(str(item[key]))
        _check_invariants(probe, status, data)
    elif kind == "narrator":
        facts.narrator_ids.add(int(data["narrator_id"]))
        facts.urls.add(narrator_page(int(data["narrator_id"])))
        for field_name in probe.fields:
            if field_name not in data:
                raise PrecheckError(
                    f"{probe.path}: field {field_name!r} is not in the response"
                )
            facts.counts.add(int(data[field_name]))
        for key in ("full_name", "name_in_chain", "rank", "kunya", "era", "location"):
            if data.get(key):
                facts.text.append(str(data[key]))
        facts.rank_null = data.get("rank") is None
        _check_invariants(probe, status, data)
    elif kind == "biography":
        facts.narrator_ids.add(int(data["narrator_id"]))
        facts.urls.add(narrator_page(int(data["narrator_id"])))
        if data.get("url"):
            facts.urls.add(str(data["url"]))
        for source in data.get("sources") or []:
            for key in ("source", "text"):
                if source.get(key):
                    facts.text.append(str(source[key]))
        _check_invariants(probe, status, data)
    elif kind == "number_index":
        _check_invariants(probe, status, data)
    else:
        raise PrecheckError(f"{probe.path}: unknown probe kind {kind!r}")


def _verify(task_id: str, expect: dict[str, Any], facts: Facts) -> None:
    """Compare the task's expectations with what the API proved."""
    for name, wanted in expect.items():
        if name in ("called", "not_called", "no_urls", "no_grade_terms"):
            continue
        if name == "numbers":
            missing = {int(number) for number in wanted} - facts.numbers
            if missing:
                raise PrecheckError(f"{task_id}: API no longer holds numbers {sorted(missing)}")
        elif name == "urls":
            have = {normalize_url(url) for url in facts.urls}
            missing = [
                url for url in wanted if normalize_url(url) not in have
            ]
            if missing:
                raise PrecheckError(f"{task_id}: API no longer holds urls {missing}")
        elif name == "narrator_id":
            if int(wanted) not in facts.narrator_ids:
                raise PrecheckError(
                    f"{task_id}: API no longer holds narrator_id {wanted}"
                )
        elif name == "count":
            if int(wanted) not in facts.counts:
                raise PrecheckError(f"{task_id}: API no longer proves count {wanted}")
        elif name == "says_none":
            if not (
                facts.rank_null
                or facts.no_grades
                or facts.empty
                or facts.not_found
                or facts.out_of_range
            ):
                raise PrecheckError(
                    f"{task_id}: no probe proves says_none "
                    "(rank null, no grade field, empty result, 404 or 422)"
                )
        elif name == "terms":
            haystack = normalize(" ".join(facts.text))
            missing = [
                term for term in wanted if normalize(term) not in haystack
            ]
            if missing:
                raise PrecheckError(f"{task_id}: API text no longer holds {missing}")
        elif name == "citations":
            have = {normalize(citation) for citation in facts.citations}
            missing = [
                citation for citation in wanted if normalize(citation) not in have
            ]
            if missing:
                raise PrecheckError(
                    f"{task_id}: API no longer prints citations {missing}"
                )
        else:
            raise PrecheckError(f"{task_id}: unknown check {name!r}")


# --- what one /api/v4 probe proves -----------------------------------------


def _ingest_units(facts: Facts, units: Iterable[dict[str, Any]]) -> None:
    """Every number, citation and name one v4 unit carries, into `facts`."""
    for unit in units:
        if unit.get("uid"):
            facts.text.append(str(unit["uid"]))
        for key in (
            "matn",
            "sanad",
            "after_matn",
            "narration",
            "collection_name",
            "kitab",
            "bab",
        ):
            if unit.get(key):
                facts.text.append(str(unit[key]))
        for number in unit.get("numbers") or []:
            if number.get("number") is not None:
                facts.numbers.add(int(number["number"]))
            if number.get("citation"):
                facts.citations.add(str(number["citation"]))
            for key in ("kitab", "bab"):
                if number.get(key):
                    facts.text.append(str(number[key]))
        for section in (unit.get("sections") or []) + (
            unit.get("paragraph_sections") or []
        ):
            for key in ("text", "label"):
                if section.get(key):
                    facts.text.append(str(section[key]))
        for route in (unit.get("routes") or []) + (unit.get("paragraph_routes") or []):
            for link in route.get("links") or []:
                for key in ("name", "label"):
                    if link.get(key):
                        facts.text.append(str(link[key]))


def _ingest_nine(facts: Facts, probe: Probe, status: int, data: Any) -> None:
    """Add what one /api/v4 probe proves to `facts`, then check its invariants."""
    kind = probe.kind
    if kind == "status":
        if status == 404:
            facts.not_found = True
        elif status == 422:
            facts.out_of_range = True
        _check_invariants(probe, status, data)
        return

    if status != 200:
        raise PrecheckError(f"{probe.path}: HTTP {status}, expected 200")
    if data is None:
        raise PrecheckError(f"{probe.path}: empty JSON body")

    if kind == "collections_nine":
        for item in data.get("items") or []:
            if item.get("name"):
                facts.text.append(str(item["name"]))
    elif kind == "search_nine":
        total = int(data.get("total", 0))
        facts.counts.add(total)
        if total == 0:
            facts.empty = True
        items = data.get("items") or []
        if "collection_count" in probe.invariants:
            facts.counts.add(len({int(item.get("collection", 0)) for item in items}))
        for item in items:
            if item.get("uid"):
                facts.text.append(str(item["uid"]))
            for key in ("matn", "collection_name", "kitab", "bab"):
                if item.get(key):
                    facts.text.append(str(item[key]))
            for number in item.get("numbers") or []:
                if number.get("number") is not None:
                    facts.numbers.add(int(number["number"]))
                if number.get("citation"):
                    facts.citations.add(str(number["citation"]))
    elif kind == "number_nine":
        if data.get("number") is not None:
            facts.numbers.add(int(data["number"]))
        if data.get("collection_name"):
            facts.text.append(str(data["collection_name"]))
        for kitab in data.get("kitabs") or []:
            facts.text.append(str(kitab))
        units = data.get("units") or []
        facts.counts.add(len(units))
        _ingest_units(facts, units)
    elif kind == "uid_nine":
        units = data.get("units") or []
        facts.counts.add(len(units))
        _ingest_units(facts, units)
    elif kind == "judgments_nine":
        for saying in [*(data.get("sayings") or []), *(data.get("other_sayings") or [])]:
            facts.text.append(str(saying["speaker"]["name"]))
            facts.text.append(str(saying["text"]))
    elif kind == "narrators_nine":
        for item in data.get("items") or []:
            uid = str(item.get("uid") or "")
            if uid.startswith("n:"):
                facts.narrator_ids.add(int(uid[2:]))
            for key in ("name", "short_name", "kunya", "nisba", "tabaqa"):
                if item.get(key):
                    facts.text.append(str(item[key]))
    elif kind == "narrator_nine":
        uid = str(data.get("uid") or "")
        if uid.startswith("n:"):
            facts.narrator_ids.add(int(uid[2:]))
        for key in (
            "name",
            "short_name",
            "kunya",
            "nisba",
            "tabaqa",
            "martaba_ibn_hajar",
            "martaba_zahabi",
        ):
            if data.get(key):
                facts.text.append(str(data[key]))
        for key in ("hadiths", "routes", "biography_entries"):
            if isinstance(data.get(key), int):
                facts.counts.add(int(data[key]))
        facts.counts.add(len(data.get("teachers") or []))
        facts.counts.add(len(data.get("students") or []))
        facts.rank_null = not (
            data.get("martaba_ibn_hajar") or data.get("martaba_zahabi")
        )
        for grade in data.get("grades") or []:
            for key in ("term", "text"):
                if grade.get(key):
                    facts.text.append(str(grade[key]))
    elif kind == "biography_nine":
        facts.counts.add(int(data.get("total") or 0))
        for entry in data.get("items") or []:
            for key in ("book_title", "text", "uid"):
                if entry.get(key):
                    facts.text.append(str(entry[key]))
    elif kind == "quote_nine":
        total = int(data.get("total") or 0)
        facts.counts.add(total)
        if total == 0:
            facts.empty = True
        for match in data.get("matches") or []:
            for citation in match.get("citations") or []:
                facts.citations.add(str(citation))
            for key in ("collection_name", "section", "uid"):
                if match.get(key):
                    facts.text.append(str(match[key]))
    else:
        raise PrecheckError(f"{probe.path}: unknown probe kind {kind!r}")
    if probe.invariants.get("no_grade_field"):
        facts.no_grades = True
    _check_invariants(probe, status, data)


def precheck(task: dict[str, Any], api_url: str, corpus: str = BUKHARI) -> None:
    """Re-verify every API-checkable expectation, or raise PrecheckError."""
    _local_only(api_url)
    nine = corpus == NINE
    task_id = task.get("id")
    probes = (PROBES_NINE if nine else PROBES).get(task_id)
    if probes is None:
        raise PrecheckError(f"{task_id}: no precheck probes; add them to check.py")
    expect = task.get("expect") or {}
    facts = Facts()
    for probe in probes:
        status, data = _get(api_url, probe)
        if nine:
            _ingest_nine(facts, probe, status, data)
        else:
            _ingest(facts, probe, status, data, expect.get("terms") or [])
    _verify(task_id, expect, facts)


def precheck_build(api_url: str, build_id: str) -> str:
    """Refuse a run whose /api/v4/collections names another Gold build.

    The task set carries its pin on its first line (``load_task_set``); run.py passes
    that id here before any task, so a run never scores today's answers against a
    build the expected values were not derived from. Returns the id it found.
    """
    _local_only(api_url)
    if not build_id:
        raise PrecheckError("the nine-mode task set carries no build_id to pin the run to")
    probe = Probe("/api/v4/collections", kind="collections_nine")
    status, data = _get(api_url, probe)
    if status != 200 or not isinstance(data, dict):
        raise PrecheckError(f"{probe.path}: HTTP {status}, expected 200")
    found = str(data.get("build_id") or "")
    if found != build_id:
        raise PrecheckError(
            f"{probe.path}: build_id {found!r}, the task set is pinned to {build_id!r}"
        )
    return found
