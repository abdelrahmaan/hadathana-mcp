#!/usr/bin/env python3
"""Gold: everything decided by a rule or a person on top of the pages as printed."""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import names
from markers import find_markers, strip_marks
from parse import DATA, PAGE_MARK, load, read_jsonl, write_jsonl

OVERRIDES = Path(__file__).parent / "overrides.jsonl"
PLACEHOLDERS = {"0", "1", "2"}  # "a woman", "and others": not one person
# Who passed a book on is not a link of its chains: al-Firabri with al-Bukhari where al-Firabri
# is named (book 1681), and Abu Ishaq ibn Sufyan, who adds his own routes to Muslim (book 711).
FIRABRI, BUKHARI, IBN_SUFYAN = "17553", "5495", "16352"
MUSLIM = 711
INTRODUCTION = "مقدمة"
SENTENCE_ENDS = ".»؟!﴾"
ACCEPTED = {"auto", "approved"}

# On a paragraph's first words, diacritics removed. First match wins.
OPENINGS = [
    ("heading", re.compile(r"^(?:[٠-٩]+\s*[-–]\s*)?\[?\s*(﷽|(كتاب|باب)\b)")),
    ("note", re.compile(r"^و?تابعه")),
    ("firabri_addition", re.compile(r"^قال الفربري")),
    ("author_comment", re.compile(r"^قال أبو عبد الله")),
    ("unnumbered", re.compile(r"^و?(حدثنا|حدثني|أخبرنا|أخبرني)(ه|ها)?\b")),
]
CHAINS = ("numbered", "unnumbered")
LIST_MARKS = re.compile(r"^(?:\s|•|\(\*\))+")  # Muslim's introduction lists its narrations this way


def _opening(text: str):
    start = LIST_MARKS.sub("", strip_marks(text)[0]).strip()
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
    open_quotes = 0  # of the current segment
    tail = ""  # the last words added to it
    broken = False  # a page mark or a page end came after them

    for page in pages:
        page_id, body = page["page_id"], page["body"]
        broken = previous_page == (page["book_id"], page_id - 1)
        if not broken:
            current = None
        previous_page = (page["book_id"], page_id)

        def add(start, end):
            nonlocal open_quotes, tail
            text = body[start:end]
            if not PAGE_MARK.fullmatch(text.strip()):
                tail = text.strip() or tail
            open_quotes += text.count("«") - text.count("»")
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
            nonlocal open_quotes
            open_quotes = 0
            segment = {
                "segment_id": f"{page['book_id']}:{page_id}:{start}",
                "kind": kind,
                "numbers": list(marker.numbers) if marker else [],
                "sub": marker.sub if marker else None,
                "local": marker.local if marker else None,
                "local_end": marker.local_end if marker else None,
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
                broken = True
                if current is None:
                    waiting.append([page_id, start + text.index("⦗"), start + text.index("⦘") + 1])
                else:
                    add(start, end)
                continue
            inside = [m for m in markers if start <= m.start < end]
            head_end = inside[0].start if inside else end
            if body[start:head_end].strip():
                # Inside a quotation a line is matn, whatever word it starts with.
                quoted = current is not None and open_quotes > 0
                unfinished = broken and current is not None and current["kind"] != "heading" and tail[-1:] not in SENTENCE_ENDS
                kind = None if quoted or unfinished else _opening(body[start:head_end])
                if kind is None and current is not None and current["kind"] == "heading":
                    kind = "chapter_text"
                if kind is not None:
                    current = open_segment(kind, start)
                elif current is None:
                    current = open_segment("unnumbered", start, open_start=True)
                add(start, head_end)
            broken = False
            for i, marker in enumerate(inside):
                current = open_segment("numbered", marker.start, marker)
                add(marker.end, inside[i + 1].start if i + 1 < len(inside) else end)
    return out


def relations(segments: list, pages: list) -> list:
    """A number printed while a quotation is still open continues the same matn, and so does a
    bracketed number alone on its line unless a new chain follows it."""
    bodies = {p["page_id"]: p["body"] for p in pages}
    out = []
    open_quotes = 0
    previous = None
    for segment in segments:
        first_page = segment["marker"][0] if segment["marker"] else None
        text = "".join(bodies[page_id][a:b] for page_id, a, b in segment["spans"])
        rule = None
        if (
            segment["kind"] == "numbered"
            and previous is not None
            and previous["kind"] in CHAINS
            and previous["spans"]
            and first_page - previous["spans"][-1][0] in (0, 1)
        ):
            if open_quotes > 0:
                rule = "marker_inside_quote"
            elif bodies[first_page][segment["marker"][1]] == "(" and _opening(text) != "unnumbered":
                rule = "bare_number_in_narration"
        if rule:
            out.append(
                {
                    "from": segment["segment_id"],
                    "to": previous["segment_id"],
                    "type": "continues_matn",
                    "rule": rule,
                    "status": "auto",
                }
            )
        else:
            open_quotes = 0
        open_quotes += text.count("«") - text.count("»")
        previous = segment
    return out


def _tidy(text: str) -> str:
    return " ".join(PAGE_MARK.sub(" ", text).split())


def _narrators(group: list, pages: dict, overrides: list, book_id: int) -> list:
    """The linked names of a report, once per id, in the order they appear."""
    pieces = [(segment, *span) for segment in group for span in segment["spans"]]
    found = []  # (position, page, link, words before it)
    quote_at = None
    previous = None  # (segment id, page id, end of the previous link)
    for order, (segment, page_id, start, end) in enumerate(pieces):
        body = pages[page_id]["body"]
        if quote_at is None and "«" in body[start:end]:
            quote_at = (order, body.index("«", start))
        for link in pages[page_id]["links"]:
            if not start <= link["start"] < end:
                continue
            since = start
            if previous and previous[:2] == (segment["segment_id"], page_id):
                since = max(start, previous[2])
            found.append(((order, link["start"]), page_id, link, _tidy(body[since:link["start"]])))
            previous = (segment["segment_id"], page_id, link["end"])

    if book_id == MUSLIM:
        transmitters = {IBN_SUFYAN}
    elif any(link["id"] == FIRABRI for _, _, link, _ in found):
        transmitters = {FIRABRI, BUKHARI}
    else:
        transmitters = set()
    out, seen = [], set()
    for position, page_id, link, before in found:
        printed = _tidy(pages[page_id]["body"][link["start"]:link["end"]])
        cleaned = names.clean(printed)
        placeholder = link["id"] in PLACEHOLDERS
        narrator = {
            "rawi_id": None if placeholder else link["id"],
            "name_in_chain": printed,
            "name_in_chain_clean": cleaned,
            "name_in_chain_plain": names.plain(cleaned),
            "zone": "unknown" if quote_at is None else "sanad" if position < quote_at else "matn",
            "role": "book_transmission" if link["id"] in transmitters else "narrator",
            "before_text": before,
            "inherited_from": None,
            "id_status": "unlinked" if placeholder else "page_link",
        }
        if placeholder:
            narrator["shamela_id"] = link["id"]
        for o in overrides:
            if (o["type"], o["book"], o["page"]) == ("narrator", pages[page_id]["book_id"], page_id) and o[
                "shamela_id"
            ] == link["id"]:
                narrator.update(id_status=o["status"], suggested_id=o["suggested_id"], evidence=o["evidence"])
                if o["status"] == "corrected":
                    narrator.update(rawi_id=o["suggested_id"], shamela_id=link["id"])
        key = narrator["rawi_id"]
        if key is None or key not in seen:
            out.append(narrator)
            seen.add(key)
    return out


def number_overrides(segments: list, overrides: list) -> dict:
    """segment_id -> the number a person put in place of a misprinted one."""
    wanted = {(o["book"], o["page"], o["marker_index"]): o["number"] for o in overrides if o["type"] == "number"}
    out, count = {}, {}
    for segment in segments:
        if not segment["marker"]:
            continue
        book = int(segment["segment_id"].split(":")[0])
        page_id = segment["marker"][0]
        index = count.get((book, page_id), 0)
        count[(book, page_id)] = index + 1
        if (book, page_id, index) in wanted:
            out[segment["segment_id"]] = wanted[(book, page_id, index)]
    return out


def reports(segments: list, relations: list, pages: list, overrides: list) -> list:
    """The product: the chain segments joined by accepted relations."""
    by_page = {p["page_id"]: p for p in pages}
    joined = {r["from"]: r["to"] for r in relations if r["status"] in ACCEPTED}
    groups: list = []
    group_of: dict = {}
    for segment in segments:
        if segment["kind"] not in CHAINS:
            continue
        group = group_of.get(joined.get(segment["segment_id"]))
        if group is None:
            group = []
            groups.append(group)
        group.append(segment)
        group_of[segment["segment_id"]] = group

    corrected = number_overrides(segments, overrides)
    out = []
    for group in groups:
        head = group[0]
        parts = []
        for segment in group:
            for printed in segment["numbers"]:
                number = corrected.get(segment["segment_id"], printed)
                parts.append(
                    {
                        "number": number,
                        "local_number": segment["local"],
                        "sub": segment["sub"],
                        "number_printed": printed if number != printed else None,
                        "segment_id": segment["segment_id"],
                    }
                )
        first_page = head["marker"][0] if head["marker"] else head["spans"][0][0]
        book_id, path = by_page[first_page]["book_id"], by_page[first_page]["path"]
        narrators = _narrators(group, by_page, overrides, book_id)
        flags = []
        if path[:1] == [INTRODUCTION]:
            flags.append("introduction")
        if book_id == MUSLIM and any(IBN_SUFYAN in (n["rawi_id"], n.get("shamela_id")) for n in narrators):
            flags.append("transmitter_addition")
        if any(s["open_start"] for s in group):
            flags.append("open_start")
        if any(n["id_status"] == "flagged" for n in narrators):
            flags.append("id_flagged")
        text = " ".join(by_page[p]["body"][a:b] for s in group for p, a, b in s["spans"])
        if text.count("«") != text.count("»"):
            flags.append("unbalanced_quotes")
        out.append(
            {
                "report_id": head["segment_id"],
                "book_id": book_id,
                "numbers": [p["number"] for p in parts],
                "parts": parts,
                "segment_ids": [s["segment_id"] for s in group],
                "path": path,
                "text": _tidy(text),
                "narrators": narrators,
                "flags": flags,
            }
        )
    return out


ZONES = {"sanad": "في السند", "matn": "في المتن", "unknown": "موضعه غير محدد"}
ROLES = {"narrator": "راوي", "book_transmission": "راوي نسخة الكتاب"}
STATUSES = {"page_link": "من رابط الصفحة", "unlinked": "بدون رقم", "flagged": "مشكوك فيه", "corrected": "متصحح"}
FLAGS = {
    "open_start": "بدايتها في صفحة لم تُسحب", "id_flagged": "فيها رقم راوي مشكوك فيه",
    "unbalanced_quotes": "علامات التنصيص «» فيها غير متوازنة",
    "introduction": "من مقدمة الكتاب، وتقطيعها غير موثوق",
    "transmitter_addition": "فيها زيادة من راوي نسخة الكتاب لم تُفصل",
}


def review(reports: list) -> str:
    """A sheet a person reads next to the book. Every line starts in Arabic."""
    lines = ["# ملف مراجعة الروايات", ""]
    for r in reports:
        book, page_id, _ = r["report_id"].split(":")
        numbers = " و ".join(str(n) for n in r["numbers"])
        lines += [f"## رواية رقم {numbers}" if numbers else "## رواية بلا رقم", ""]
        locals_ = [str(p["local_number"]) for p in r["parts"] if p["local_number"] is not None]
        if locals_:
            lines.append(f"- الترتيب داخل الكتاب: {'، '.join(locals_)}")
        printed = [str(p["number_printed"]) for p in r["parts"] if p["number_printed"] is not None]
        if printed:
            lines.append(f"- المطبوع في الصفحة قبل التصحيح: {'، '.join(printed)}")
        lines.append(f"- الموضع: {' ← '.join(r['path']) or 'غير معروف'}")
        lines.append(f"- الصفحة: https://shamela.ws/book/{book}/{page_id}")
        lines.append(f"- النص: {r['text']}")
        lines += [f"- تنبيه: {FLAGS[flag]}" for flag in r["flags"]]
        lines += ["", "الرواة:" if r["narrators"] else "لا توجد روابط رواة.", ""]
        for n in r["narrators"]:
            line = (
                f"- الراوي: {n['name_in_chain_clean']} | المعرف: {n['rawi_id'] or 'لا يوجد'} | "
                f"{ZONES[n['zone']]} | {ROLES[n['role']]} | {STATUSES[n['id_status']]}"
            )
            if "evidence" in n:
                line += f" | المقترح: {n['suggested_id'] or 'غير محدد'} | الدليل: {n['evidence']}"
            lines.append(line)
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("book", type=int)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--review", type=Path, help="also write a sheet to read next to the book")
    args = parser.parse_args()

    pages = load(args.book, args.data)
    parts = segments(pages)
    links = relations(parts, pages)
    built = reports(parts, links, pages, read_jsonl(OVERRIDES))
    gold = args.data / "gold" / "shamela_v2" / str(args.book)
    for name, rows in (("segments", parts), ("relations", links), ("reports", built)):
        write_jsonl(gold / f"{name}.jsonl", rows)
    if args.review:
        args.review.parent.mkdir(parents=True, exist_ok=True)
        args.review.write_text(review(built), encoding="utf-8")
    print(f"{len(parts)} segments, {len(links)} relations and {len(built)} reports written to {gold}")


if __name__ == "__main__":
    main()
