#!/usr/bin/env python3
"""Silver: the saved pages as printed, with the position of everything in them.

    python3 parse.py 711

Reads data/bronze, writes data/silver. Decides nothing about the content.
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

DATA = Path(__file__).parent / "data"
PAGE_MARK = re.compile(r"⦗([٠-٩]+)⦘")
NARRATOR_LINK = re.compile(r"shamela\.ws/narrator/(\d+)")
PATH_TITLE = "مسار الصفحة الحالية"
BOOK_INDEX = "فهرس الكتاب"
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}


class _PageReader(HTMLParser):
    """Walks the tags once. A tree would close a narrator link at the end of its
    paragraph, and the site does leave links open across a printed-page mark."""

    def __init__(self, page_id: int):
        super().__init__()
        self.page_id = str(page_id)
        self.found = False
        self.printed_page = ""
        self.part = ""
        self.special_number = None
        self.next_page_id = None
        self.path: list = []
        self.body: list = []
        self.length = 0
        self.footnotes: list = []
        self.links: list = []
        self.quoted: list = []
        self.paragraphs = 0
        self._inside = 0  # depth of <div> inside the book text
        self._skip = None  # [tag, depth] of a site button being passed over
        self._footnote = False
        self._link = None
        self._spans: list = []  # start offset of an open quoted span, else None
        self._path_state = 0  # 1: title seen, 2+: inside the path <div>
        self._path_link = None

    def _write(self, text: str) -> None:
        if self._footnote:
            self.footnotes.append(text)
        else:
            self.body.append(text)
            self.length += len(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if attrs.get("id") == "fld_part_top":
            self.part = attrs.get("value", "")
        elif attrs.get("id") == "fld_specialNum_top" and (attrs.get("value") or "").isdigit():
            self.special_number = int(attrs["value"])
        elif attrs.get("id") == "bu_load_next" and (attrs.get("data-next-id") or "").isdigit():
            self.next_page_id = int(attrs["data-next-id"])

        if not self._inside:
            if tag == "div" and "nass" in classes and attrs.get("data-page-id") == self.page_id:
                self.found, self._inside = True, 1
                self.printed_page = attrs.get("data-page-num", "")
            elif self._path_state == 1 and tag == "div" and "size-12" in classes:
                self._path_state = 2
            elif self._path_state >= 2 and tag == "a":
                self._path_link = []
            return

        if self._skip:
            self._skip[1] += tag == self._skip[0]
            return
        if (tag == "a" and "btn_tag" in classes) or (tag == "span" and "anchor" in classes):
            self._skip = [tag, 1]
        elif tag == "div":
            self._inside += 1
        elif tag == "p":
            self._footnote = "hamesh" in classes
            if self._footnote:
                if self.footnotes:
                    self.footnotes.append("\n")
            else:
                if self.paragraphs:
                    self._write("\n")
                self.paragraphs += 1
        elif tag == "br":
            self._write("\n")
        elif tag == "span":
            self._spans.append(self.length if "c2" in classes and not self._footnote else None)
        elif tag == "a" and not self._footnote:
            match = NARRATOR_LINK.search(attrs.get("href") or "")
            if match:
                self._link = {"id": match[1], "start": self.length}

    def handle_endtag(self, tag):
        if not self._inside:
            if self._path_link is not None and tag == "a":
                title = "".join(self._path_link).strip()
                if title and title != BOOK_INDEX:
                    self.path.append(title)
                self._path_link = None
            elif self._path_state >= 2 and tag == "div":
                self._path_state = 0
            return
        if self._skip:
            self._skip[1] -= tag == self._skip[0]
            if not self._skip[1]:
                self._skip = None
            return
        if tag == "div":
            self._inside -= 1
        elif tag == "p":
            self._footnote = False
        elif tag == "span" and self._spans:
            start = self._spans.pop()
            if start is not None:
                self.quoted.append([start, self.length])
        elif tag == "a" and self._link:
            self.links.append({**self._link, "end": self.length})
            self._link = None

    def handle_data(self, data):
        if self._inside:
            if not self._skip:
                self._write(data)
        elif self._path_link is not None:
            self._path_link.append(data)
        elif PATH_TITLE in data:
            self._path_state = 1


def parse_page(html: str, book_id: int, page_id: int) -> dict:
    reader = _PageReader(page_id)
    reader.feed(html)
    reader.close()
    body = "".join(reader.body)
    footnotes = "".join(reader.footnotes)
    if not reader.found or not (body + footnotes).strip():  # some pages are all footnote
        raise ValueError(f"book {book_id} page {page_id}: no book text in the saved page")
    return {
        "book_id": book_id,
        "page_id": page_id,
        "printed_page": reader.printed_page,
        "part": reader.part,
        "path": reader.path,
        "special_number": reader.special_number,
        "next_page_id": reader.next_page_id,
        "body": body,
        "footnotes": footnotes,
        "links": reader.links,
        "page_marks": [{"number": int(m[1]), "start": m.start(), "end": m.end()} for m in PAGE_MARK.finditer(body)],
        "quoted": sorted(reader.quoted),
    }


class _Node:
    def __init__(self, tag, attrs=()):
        self.tag, self.attrs, self.children = tag, dict(attrs), []

    @property
    def classes(self):
        return (self.attrs.get("class") or "").split()

    @property
    def elements(self):
        return [c for c in self.children if isinstance(c, _Node)]

    def walk(self):
        yield self
        for child in self.elements:
            yield from child.walk()

    def text(self):
        def parts(node):
            for child in node.children:
                if isinstance(child, str):
                    yield child
                elif child.tag == "br":
                    yield " "
                else:
                    yield from parts(child)

        return " ".join("".join(parts(self)).split())


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__()
        self.root = _Node("root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def _bold_label(node):
    first = node.elements[:1]
    return first[0].text() if first and first[0].tag == "b" else ""


def parse_narrator(html: str, narrator_id: str) -> dict:
    tree = _Tree()
    tree.feed(html)
    root = tree.root
    box = next(
        (n for n in root.walk() if any(_bold_label(c).rstrip(": ") == "الاسم" for c in n.elements)), None
    )
    if box is None:
        raise ValueError(f"narrator {narrator_id}: no profile in the saved page")

    fields, jarh, in_jarh = {}, [], False
    for child in box.elements:
        if child.tag == "h4":
            in_jarh = True
        elif child.tag != "div":
            continue
        elif not in_jarh:
            label = _bold_label(child)
            if label:
                fields[label.rstrip(": ")] = child.text()[len(label):].lstrip(" :")
        elif "alert" in child.classes:
            jarh.append({"scholar": child.text(), "quotes": []})
        elif jarh and child.text():
            jarh[-1]["quotes"].append(child.text())
    name = next(n.text() for n in root.walk() if n.tag == "h1")
    return {"id": narrator_id, "name": name, "fields": fields, "jarh_wa_tadil": jarh}


def write_jsonl(path: Path, rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def read_jsonl(path: Path) -> list:
    with open(path, encoding="utf-8") as lines:
        return [json.loads(line) for line in lines if line.strip()]


def load(book_id: int, data: Path = DATA) -> list:
    """The silver pages of a book, in page order."""
    return read_jsonl(data / "silver" / str(book_id) / "pages.jsonl")


def _saved(folder: Path) -> list:
    """(id, text) of every saved page in a bronze folder, in id order."""
    files = sorted(folder.glob("*.html.gz"), key=lambda f: int(f.name.split(".")[0]))
    return [(f.name.split(".")[0], gzip.decompress(f.read_bytes()).decode("utf-8")) for f in files]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("book", type=int)
    parser.add_argument("--data", type=Path, default=DATA)
    args = parser.parse_args()

    saved = _saved(args.data / "bronze" / str(args.book) / "pages")
    pages = [parse_page(text, args.book, int(i)) for i, text in saved]
    write_jsonl(args.data / "silver" / str(args.book) / "pages.jsonl", pages)

    narrators, unread = [], []
    for narrator_id, text in _saved(args.data / "bronze" / "narrators"):
        try:
            narrators.append(parse_narrator(text, narrator_id))
        except ValueError as error:
            unread.append(str(error))
    if unread:  # the profile page changed shape: keep the last narrators rather than lose them
        for line in unread:
            print(line)
        print(f"{len(pages)} pages written; {len(unread)} narrator profiles unreadable, narrators.jsonl left as it was")
        sys.exit(1)
    write_jsonl(args.data / "silver" / "narrators.jsonl", narrators)
    print(f"{len(pages)} pages and {len(narrators)} narrators written to {args.data / 'silver'}")


if __name__ == "__main__":
    main()
