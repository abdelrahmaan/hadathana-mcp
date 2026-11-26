#!/usr/bin/env python3
"""Fetch shamela.ws book pages: the text, the linked narrators and each narrator's profile.

    python3 shamela_fetch.py https://shamela.ws/book/1681/10
    python3 shamela_fetch.py https://shamela.ws/book/1681/10 --count 20 -o bukhari.json

The last number in a URL is Shamela's page id, not the hadith number.
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

BASE = "https://shamela.ws"
DELAY = 1.5  # seconds between requests, to stay light on the site
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}


class Node:
    def __init__(self, tag, attrs=()):
        self.tag, self.attrs, self.children = tag, dict(attrs), []

    @property
    def classes(self):
        return (self.attrs.get("class") or "").split()

    @property
    def elements(self):
        return [c for c in self.children if isinstance(c, Node)]

    def walk(self):
        yield self
        for child in self.elements:
            yield from child.walk()

    def text(self, skip=lambda node: False):
        def parts(node):
            for child in node.children:
                if isinstance(child, str):
                    yield child
                elif child.tag == "br":
                    yield " "
                elif not skip(child):
                    yield from parts(child)

        return " ".join("".join(parts(self)).split())


class Tree(HTMLParser):
    def __init__(self):
        super().__init__()
        self.root = Node("root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs)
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


_last_request = 0.0


def fetch(url):
    global _last_request
    for attempt in range(1, 4):
        time.sleep(max(0.0, _last_request + DELAY - time.monotonic()))
        _last_request = time.monotonic()
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "shamela-fetch/1.0"})
            with urllib.request.urlopen(request, timeout=40) as response:
                tree = Tree()
                tree.feed(response.read().decode("utf-8", "replace"))
                return tree.root
        except urllib.error.HTTPError as error:
            if attempt == 3 or (error.code < 500 and error.code != 429):
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise
        time.sleep(5 * attempt)


def parse_page(root, url, page_id):
    block = next(
        (n for n in root.walk() if "nass" in n.classes and n.attrs.get("data-page-id") == page_id), None
    )
    if block is None:
        sys.exit(f"{url}: no book text found on this page")

    def is_ui(node):
        return "btn_tag" in node.classes or "anchor" in node.classes

    paragraphs = [n for n in block.walk() if n.tag == "p"]
    text = [p.text(is_ui) for p in paragraphs if "hamesh" not in p.classes]
    narrators = []
    for node in block.walk():
        match = node.tag == "a" and re.search(r"/narrator/(\d+)", node.attrs.get("href") or "")
        if match:
            narrators.append(
                {"id": match[1], "name_in_text": node.text().strip(" ،:"), "url": f"{BASE}/narrator/{match[1]}"}
            )
    return {
        "url": url,
        "title": next(n.text() for n in root.walk() if n.tag == "title"),
        "printed_page": block.attrs.get("data-page-num"),
        "hadith_numbers": [m[1] for line in text if (m := re.match(r"([٠-٩0-9]+)\s*[-–]", line))],
        "text": "\n".join(text),
        "footnotes": "\n".join(p.text(is_ui) for p in paragraphs if "hamesh" in p.classes),
        "narrators": narrators,
        "next_page_id": next(
            (n.attrs.get("data-next-id") for n in root.walk() if n.attrs.get("id") == "bu_load_next"), None
        ),
    }


def bold_label(node):
    first = node.elements[:1]
    return first[0].text() if first and first[0].tag == "b" else ""


def parse_narrator(root, url):
    box = next(
        (n for n in root.walk() if any(bold_label(c).rstrip(": ") == "الاسم" for c in n.elements)), None
    )
    if box is None:
        sys.exit(f"{url}: no narrator profile found on this page")

    fields, jarh, in_jarh = {}, [], False
    for child in box.elements:
        if child.tag == "h4":
            in_jarh = True
        elif child.tag != "div":
            continue
        elif not in_jarh:
            label = bold_label(child)
            if label:
                fields[label.rstrip(": ")] = child.text()[len(label):].lstrip(" :")
        elif "alert" in child.classes:
            jarh.append({"scholar": child.text(), "quotes": []})
        elif jarh and child.text():
            jarh[-1]["quotes"].append(child.text())
    name = next(n.text() for n in root.walk() if n.tag == "h1")
    return {"url": url, "name": name, "fields": fields, "jarh_wa_tadil": jarh}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("urls", nargs="+", help="https://shamela.ws/book/<book>/<page>")
    parser.add_argument("--count", type=int, default=1, help="pages to read from each URL onward (default 1)")
    parser.add_argument("-o", "--out", type=Path, default=Path("shamela.json"), help="overwritten on each run")
    args = parser.parse_args()

    result = {"pages": [], "narrators": {}}
    for given in args.urls:
        match = re.search(r"shamela\.ws/book/(\d+)(?:/(\d+))?", given)
        if not match:
            sys.exit(f"not a shamela.ws book URL: {given}")
        book_id, page_id = match[1], match[2] or "1"
        for _ in range(args.count):
            url = f"{BASE}/book/{book_id}/{page_id}"
            page = parse_page(fetch(url), url, page_id)
            for narrator in page["narrators"]:
                if narrator["id"] not in result["narrators"]:
                    result["narrators"][narrator["id"]] = parse_narrator(fetch(narrator["url"]), narrator["url"])
            page_id = page.pop("next_page_id")
            result["pages"].append(page)
            # Saved after every page, so a long run that stops keeps what it read.
            args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            note = "" if page["narrators"] else "  (this page has no narrator links)"
            print(f"{url}: {len(page['narrators'])} narrators{note}", flush=True)
            if not page_id:
                break
    print(f"saved {len(result['pages'])} pages and {len(result['narrators'])} narrators to {args.out}")


if __name__ == "__main__":
    main()
