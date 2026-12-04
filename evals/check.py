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

Arabic-Indic (٠-٩) and Persian (۰-۹) digits become ASCII before anything is
compared, and hadith numbers compare as whole tokens: 221 is not found inside
1221.
"""

from __future__ import annotations

import json
import os
import re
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
        elif name == "called":
            checks[name] = {str(tool) for tool in wanted} <= calls
        elif name == "not_called":
            checks[name] = not ({str(tool) for tool in wanted} & calls)
        else:
            raise ValueError(f"{task.get('id')}: unknown check {name!r}")
    return checks


# --- tasks -----------------------------------------------------------------


def load_tasks(path: str | Path) -> list[dict[str, Any]]:
    """Read tasks.jsonl, one task per non-empty line."""
    tasks: list[dict[str, Any]] = []
    for line_number, line in enumerate(
        Path(path).read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            tasks.append(json.loads(line))
        except json.JSONDecodeError as error:
            raise ValueError(f"{path}:{line_number}: {error}") from error
    return tasks


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def validate_tasks(tasks: list[dict[str, Any]]) -> None:
    """The shape the brief fixes: 21 tasks, 11 multi-step, typed checks only."""
    _require(len(tasks) == 21, f"expected 21 tasks, got {len(tasks)}")
    ids = [task.get("id") for task in tasks]
    _require(len(set(ids)) == len(ids), "task ids are not unique")
    multi_step = sum("multi-step" in task.get("covers", []) for task in tasks)
    _require(multi_step == 11, f"expected 11 multi-step tasks, got {multi_step}")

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
        _require(task_id in PROBES, f"{task_id}: no precheck probes")
        expect = task.get("expect")
        _require(isinstance(expect, dict) and expect, f"{task_id}: empty expect")
        unknown = set(expect) - CHECK_NAMES
        _require(not unknown, f"{task_id}: unknown checks {sorted(unknown)}")
        for name in ("numbers", "urls", "terms", "called", "not_called"):
            if name in expect:
                _require(
                    isinstance(expect[name], list),
                    f"{task_id}: {name} must be a list",
                )

        for name in ("called", "not_called"):
            if name in expect:
                bad = [tool for tool in expect[name] if tool not in TOOL_NAMES]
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


@dataclass
class Facts:
    """What the local API proves, accumulated across a task's probes."""

    numbers: set[int] = field(default_factory=set)
    urls: set[str] = field(default_factory=set)
    narrator_ids: set[int] = field(default_factory=set)
    counts: set[int] = field(default_factory=set)
    text: list[str] = field(default_factory=list)
    rank_null: bool = False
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
    """GET one probe; HTTP errors are returned, transport errors are loud."""
    url = api_url.rstrip("/") + probe.path
    if probe.params:
        url = f"{url}?{urllib.parse.urlencode(probe.params)}"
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
        try:
            data = json.loads(body) if body else None
        except json.JSONDecodeError:
            data = None
        return error.code, data
    except OSError as error:
        raise PrecheckError(f"cannot reach {url}: {error}") from error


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
        if name in ("called", "not_called"):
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
                or facts.empty
                or facts.not_found
                or facts.out_of_range
            ):
                raise PrecheckError(
                    f"{task_id}: no probe proves says_none "
                    "(rank null, empty result, 404 or 422)"
                )
        elif name == "terms":
            haystack = normalize(" ".join(facts.text))
            missing = [
                term for term in wanted if normalize(term) not in haystack
            ]
            if missing:
                raise PrecheckError(f"{task_id}: API text no longer holds {missing}")
        else:
            raise PrecheckError(f"{task_id}: unknown check {name!r}")


def precheck(task: dict[str, Any], api_url: str) -> None:
    """Re-verify every API-checkable expectation, or raise PrecheckError."""
    _local_only(api_url)
    task_id = task.get("id")
    probes = PROBES.get(task_id)
    if probes is None:
        raise PrecheckError(f"{task_id}: no precheck probes; add them to check.py")
    expect = task.get("expect") or {}
    facts = Facts()
    for probe in probes:
        status, data = _get(api_url, probe)
        _ingest(facts, probe, status, data, expect.get("terms") or [])
    _verify(task_id, expect, facts)
