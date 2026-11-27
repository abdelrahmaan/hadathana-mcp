# Shamela Bronze-to-Reports Implementation Plan (milestones 1 and 2)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** From a sample of Sahih Muslim (book 711), produce report records (numbers, text, linked narrators) that a person can review, with checks proving nothing was lost. Pages of Sahih al-Bukhari (book 1681) stay as parser regression fixtures.

**Why book 711** (measured 2026-11-26, 20 random pages per edition): the Turkish edition has narrator links on 18 pages, the other 2 being heading pages; the Abd al-Baqi edition (book 1727) has none. The card of 711 says Abd al-Baqi's numbers were added. A paragraph there reads `16 - (15)`: 16 is the entry's number inside its kitab and 15 is Abd al-Baqi's number, which several entries share. Last page id: 9037.

**Architecture:** Four offline-separable scripts: `fetch.py` (network, raw pages), `parse.py` (the page as printed, character offsets), `build.py` (segments, relations, reports, hand overrides), `check.py` (invariants, never edits). Each layer reads only the files of the layer before it.

**Tech Stack:** Python 3.9 standard library only; `unittest`; JSON Lines.

**Spec:** `docs/superpowers/specs/2026-11-26-shamela-medallion-design.md` (v3)

## Global Constraints

- Python 3.9.6 on this machine: every module starts with `from __future__ import annotations`. No third-party package, no LLM step.
- Only `fetch.py` touches the network: User-Agent `shamela-fetch/1.0`, 3 s between requests, one at a time, 3 attempts, 40 s timeout, at most 1500 requests per run unless the owner raises it with `--limit`. The site publishes no limit; these numbers are cautious guesses.
- Pulled content is not used to train models (`ai-train=no`) and nothing ships in an app before the Shamela project gives permission.
- Narrator ids come only from page links. Ids `0`, `1`, `2` become `rawi_id: null`. An id changes only through `overrides.jsonl`.
- Text is never rewritten. Every span is `[page_id, start, end]`, character offsets into silver `body`.
- Data: `data/bronze/<book>/pages/<id>.html.gz`, `data/bronze/narrators/<id>.html.gz`, `data/bronze/<book>/fetch_log.jsonl`, `data/silver/<book>/pages.jsonl`, `data/silver/narrators.jsonl`, `data/gold/shamela_v2/<book>/{segments,relations,reports}.jsonl`.
- Tests: `python3 -m unittest discover -s tests -v`. Fixtures are `tests/fixtures/<book>-<page>.html.gz` and `tests/fixtures/narrator-<id>.html.gz`, copied from bronze. The test helpers are `page(n, book=1681)` and `html(n, book=1681)`.
- Local git repo only: no remote, no push. Commit messages end with the attribution lines of the executing session.

## Review Focus

1. A cut-off response arrives with status 200: it must not be saved as bronze (Task 1).
2. A page returns 200 with no book text: parsing stops and names the page (Task 2).
3. Fetched pages are not consecutive: text after the gap is never glued to the report before it (Task 4).
4. The same input is built twice: output files are byte-identical (Task 5).
5. A number is misprinted: the printed value is kept, and without an override `check.py` reports it (Task 6).

---

### Task 1: Bronze (`fetch.py`)

**Files:** Create `.gitignore` (`data/`, `__pycache__/`), `fetch.py`, `tests/test_fetch.py`, `tests/gold/pages-711.txt`, `tests/gold/pages-1681.txt`.

**Interfaces (produces):**
- `parse_ranges(spec: str) -> list[int]` (sorted, unique)
- `fetch_one(url: str, dest: Path, get: Callable[[str], bytes] = http_get, sleep=time.sleep) -> str` returning `fetched`, `cached`, `missing` (404), `refused` (403, or a challenge page) or `failed`
- `fetch_many(jobs: list, block_file: Path, get=http_get, sleep=time.sleep, now=time.time, limit: int = 1500) -> str` over `(url, dest)` pairs, returning `done`, `limit` or `stopped`; only real requests count toward `limit`
- A `refused` answer (status 403, or a `cf-mitigated` response header) writes `{url, status, at}` to `data/bronze/blocked.json`. For 24 hours after `at`, `fetch_many` sends nothing and returns `stopped`; deleting the file is the owner's override.
- On 429 or a 5xx it waits `Retry-After` when sent, else 30, 60, then 120 s. The run stops at the first `refused` and after 5 `failed` URLs in a row; running it again continues from the saved files. No proxies, identity changes or other way around a block. A page without narrator links is a normal page, not a failure.
- `narrator_jobs(pages: Iterable[bytes], folder: Path) -> list[tuple[str, Path]]`: each linked id once, in numeric order, without the placeholders 0-2 and without ids already saved or marked missing. The folder is shared by every book, so a narrator is requested once ever.
- A narrator answered 404 leaves `<id>.missing` and is not asked for again.
- CLI: `python3 fetch.py <book> --pages-file <file> [--narrators]`; `--narrators` then runs `narrator_jobs` over the book's bronze pages.

- [ ] **Step 1:** `git init` in the project folder.
- [ ] **Step 2: Write the failing tests**

```python
def test_ranges(self):
    self.assertEqual(parse_ranges("16,13,2237-2239"), [13, 16, 2237, 2238, 2239])

def test_each_narrator_is_requested_once(self):
    link = lambda i: f'<a href="https://shamela.ws/narrator/{i}">x</a>'.encode()
    (self.tmp / "710.html.gz").write_bytes(b"saved")
    (self.tmp / "999.missing").touch()
    jobs = narrator_jobs([link(2472) + link(2) + link(710), link(2472) + link(128) + link(999)], self.tmp)
    self.assertEqual([dest.name for _, dest in jobs], ["128.html.gz", "2472.html.gz"])

def test_refusal_stops_the_run(self):
    calls = []
    def get(url):
        calls.append(url); raise HTTPError(url, 403, "Forbidden", {}, None)
    jobs = [(f"u{i}", self.tmp / f"{i}.gz") for i in range(10)]
    block = self.tmp / "blocked.json"
    run = lambda at: fetch_many(jobs, block, get=get, sleep=lambda s: None, now=lambda: at)
    self.assertEqual(run(1000), "stopped")
    self.assertEqual(run(1000 + 3600), "stopped")        # still cooling down
    self.assertEqual(calls, ["u0"])
    run(1000 + 25 * 3600)
    self.assertEqual(calls, ["u0", "u0"])

def test_run_stops_at_the_limit(self):
    jobs = [(f"u{i}", self.tmp / f"{i}.gz") for i in range(5)]
    out = fetch_many(jobs, self.tmp / "b.json", get=lambda u: b"<html></html>", sleep=lambda s: None, limit=2)
    self.assertEqual((out, len(list(self.tmp.glob("*.gz")))), ("limit", 2))

def test_rate_limit_waits_then_succeeds(self):
    waits, answers = [], [HTTPError("u", 429, "Too Many", {}, None), b"<html></html>"]
    def get(url):
        a = answers.pop(0)
        if isinstance(a, Exception): raise a
        return a
    self.assertEqual(fetch_one("u", self.tmp / "1.gz", get=get, sleep=waits.append), "fetched")
    self.assertIn(30, waits)

def test_cut_off_response_is_not_saved(self):
    dest = self.tmp / "1.html.gz"
    self.assertEqual(fetch_one("u", dest, get=lambda u: b"<html><div", sleep=lambda s: None), "failed")
    self.assertFalse(dest.exists())

def test_saved_page_is_not_fetched_again(self):
    dest = self.tmp / "1.html.gz"
    self.assertEqual(fetch_one("u", dest, get=lambda u: b"<html></html>\n"), "fetched")
    self.assertEqual(fetch_one("u", dest, get=self.fail), "cached")
    self.assertEqual(gzip.decompress(dest.read_bytes()), b"<html></html>\n")
```

- [ ] **Step 3:** Run the tests; expected: FAIL (no module `fetch`).
- [ ] **Step 4: Implement.** A response is whole when its stripped bytes end with `</html>`. Write to `<dest>.tmp`, then `os.replace`. Append `{url, status, at}` to the fetch log for every URL. Exit code 1 if any URL is `failed`.
- [ ] **Step 5:** Run the tests; expected: PASS.
- [ ] **Step 6:** Write each page list as one line.
  `pages-711.txt`: `5,79-83,100-103,169,539,627,738,1000-1002,2905,3350,3416,3528,3711,4278,5363,5557,5584,6309,6513,7139,8046,8218,8504` (the scattered ones come from `random.Random(242).sample(range(90, 8700), 20)`).
  `pages-1681.txt`: `10,12,13,17,119,332,516,689,753,1133,4511,6042,9852`.
- [ ] **Step 7:** Run the CLI for both books with `--narrators`; expected: no `failed`. Copy into `tests/fixtures/`: every page of `pages-1681.txt`, pages 80-83, 100, 102 and 1000 of 711, and narrator 2472.
- [ ] **Step 8:** Commit `feat: fetch raw Shamela pages and narrators`.

### Task 2: Silver (`parse.py`)

**Files:** Create `parse.py`, `tests/test_parse.py`.

**Interfaces (produces):**
- `parse_page(html: str, book_id: int, page_id: int) -> dict` with keys `book_id`, `page_id`, `printed_page: str`, `part: str`, `path: list[str]`, `special_number: int | None`, `next_page_id: int | None`, `body: str`, `footnotes: str`, `links: [{id: str, start, end}]`, `page_marks: [{number: int, start, end}]`, `quoted: [[start, end]]` (class `c2`).
- `parse_narrator(html: str, narrator_id: str) -> dict` with `id`, `name`, `fields: dict`, `jarh_wa_tadil: [{scholar, quotes}]` (move the logic from `shamela_fetch.py`, whose output matched 22 of 22 raw profiles).
- `load(book_id)` / CLI `python3 parse.py <book>`.

- [ ] **Step 1: Write the failing tests**

```python
def test_page_516(self):
    p = page(516)
    self.assertEqual([l["id"] for l in p["links"]], ["5178", "2472", "6361", "128", "710", "3026"])
    self.assertEqual((p["special_number"], p["printed_page"], p["part"]), (299, "67", "1"))
    self.assertEqual(p["path"], ["كتاب الحيض", "باب مباشرة الحائض"])

def test_link_split_by_page_mark(self):          # page 119
    p = page(119)
    self.assertEqual(len(p["links"]), 10)
    link = next(l for l in p["links"] if l["id"] == "5561")
    self.assertEqual(p["body"][link["start"]:link["end"]], "مُحَمَّدُ\n⦗٢٣⦘\nبْنُ الْحَسَنِ الْوَاسِطِيُّ،")
    self.assertEqual([m["number"] for m in p["page_marks"]], [23])

def test_muslim_page(self):
    p = page(100, 711)
    self.assertEqual([l["id"] for l in p["links"]], ["3889", "5820", "5577", "2638", "3004", "1091"])
    self.assertEqual((p["special_number"], p["printed_page"], p["part"]), (15, "33", "1"))

def test_footnotes_are_not_body(self):           # page 753
    p = page(753)
    self.assertTrue(p["footnotes"].strip())
    self.assertNotIn(p["footnotes"].strip()[:40], p["body"])

def test_no_book_text(self):
    with self.assertRaisesRegex(ValueError, "page 5"):
        parse_page("<html></html>", 1681, 5)

def test_narrator(self):
    self.assertIn("سفيان بن سعيد", parse_narrator(narrator_html("2472"), "2472")["name"])
```

- [ ] **Step 2:** Run; expected: FAIL.
- [ ] **Step 3: Implement** a flat `HTMLParser` event reader (no element tree). `body` is every text event inside `div.nass[data-page-id=<id>]` except `p.hamesh`, `a.btn_tag` and `span.anchor`, with `"\n"` added before each body paragraph after the first and no other change. A narrator link stays open until its own `</a>`; a `btn_tag` anchor nested inside it must not close it. `path` is the links under "مسار الصفحة الحالية" without "فهرس الكتاب"; `part` is `fld_part_top`; `special_number` is `fld_specialNum_top`.
- [ ] **Step 4:** Run; expected: PASS. **Step 5:** Commit `feat: parse pages and narrator profiles`.

### Task 3: Number markers (`markers.py`)

**Files:** Create `markers.py`, `tests/test_markers.py`.

**Interfaces (produces):**
- `strip_marks(text: str) -> tuple[str, list[int]]`: text without Unicode `Mn` characters, and each kept character's original offset.
- `@dataclass(frozen=True) class Marker: start: int; end: int; numbers: tuple; sub: int | None; local: int | None` (offsets in the original text; `sub` is `None` without meem, `0` for a bare meem, otherwise its index; `local` is the in-kitab number of the `16 - (15)` form, else `None`)
- `find_markers(text: str) -> list[Marker]`

- [ ] **Step 1: Write the failing tests** (each row: input, expected `(numbers, sub)` list)

```python
CASES = [
    ("٢٩٩ - حَدَّثَنَا", [((299,), None)]),
    ("٤٠٨ - ٤٠٩ - حَدَّثَنَا", [((408, 409), None)]),
    ("٦٢ (م ١) - حَدَّثَنَا", [((62,), 1)]),
    ("١٣٩٠ م (٣) - حَدَّثَنَا", [((1390,), 3)]),
    ("٩٩ (م) - وَقَالَ", [((99,), 0)]),
    ("مُحَمَّدُ\n⦗٢٣⦘\nبْنُ", []),
    ("قَالَ: ٣ ثُمَّ", []),
]
def test_muslim_form(self):
    [m] = find_markers("١٦ - (١٥) حَدَّثَنَا")
    self.assertEqual((m.numbers, m.local, m.sub), ((15,), 16, None))

def test_offsets_are_in_the_original_text(self):
    text = "قَالَ: «شَيْءٌ ٣٠٠ - وَكَانَ"
    [m] = find_markers(text)
    self.assertEqual(text[m.start:m.end].strip(), "٣٠٠ -")
```

- [ ] **Step 2:** Run; expected: FAIL.
- [ ] **Step 3: Implement** on the stripped text, where `N = "[٠-٩]{1,4}"`. Try the two-number form first, `(?<![^\s])(N)\s*[-–]\s*\(\s*(N)\s*\)(?=\s)` (local, then number); text it matches is not offered to the second pattern:
  `(?<![^\s])(N(?:\s*[-–]\s*N)*)\s*(\(\s*م[^)]{0,4}\)|م(?:\s*\([^)]{0,4}\))?)?\s*[-–](?=\s)`
  A range keeps exactly the printed values.
- [ ] **Step 4:** Run; expected: PASS. **Step 5:** Commit `feat: find hadith number markers`.

### Task 4: Segments and continued matn (`build.py`)

**Files:** Create `build.py`, `tests/test_segments.py`.

**Interfaces:** consumes `parse_page`, `find_markers`. Produces:
- `segments(pages: list[dict]) -> list[dict]`: `{segment_id: "<book>:<page>:<start>", kind, numbers: [int], sub, local, marker: [page, start, end] | None, spans: [[page, start, end]], open_start: bool}`
- `relations(segments, pages) -> list[dict]`: `{from, to, type: "continues_matn", rule: "marker_inside_quote", status: "auto"}`

Rules, on each paragraph start after `strip_marks`, first match wins; a marker anywhere also cuts:

| Paragraph starts with | Kind |
|---|---|
| a number marker | `numbered` |
| `﷽`, `كتاب`, `باب` (whole paragraph) | `heading` |
| `تابعه`, `وتابعه` | `note` |
| `قال الفربري` | `firabri_addition` |
| `قال أبو عبد الله` | `author_comment` |
| `حدثنا`, `حدثني`, `أخبرنا`, `أخبرني`, each with or without `و` | `unnumbered` |
| anything else, right after a heading | `chapter_text` |
| anything else | continues the current segment |

Blank paragraphs are ignored. A page whose id is not the previous id + 1 never continues the previous segment: if its first paragraph matches no rule, it opens an `unnumbered` segment with `open_start: true`. Tests build such pages with a helper `fake_page(body, page_id=1, links=())` in `tests/helpers.py`, next to `page(n)` and `html(n)`, which read the fixtures.

- [ ] **Step 1: Write the failing tests**

```python
def test_one_matn_three_numbers(self):
    s = segments([page(516)])
    self.assertEqual([x["numbers"] for x in s], [[299], [300], [301]])
    self.assertEqual([(r["from"], r["to"]) for r in relations(s, [page(516)])],
                     [(s[1]["segment_id"], s[0]["segment_id"]), (s[2]["segment_id"], s[1]["segment_id"])])

def test_kinds(self):
    expect = {689: ["numbered"], 332: ["numbered", "numbered"], 13: ["numbered", "note"],
              119: ["heading", "chapter_text", "numbered", "unnumbered"],
              17: ["heading", "heading", "heading", "chapter_text"]}
    for n, kinds in expect.items():
        self.assertEqual([x["kind"] for x in segments([page(n)])], kinds, n)
    self.assertEqual(segments([page(689)])[0]["numbers"], [408, 409])
    self.assertEqual(relations(segments([page(332)]), [page(332)]), [])

def test_muslim_routes_stay_separate(self):
    pages = [page(n, 711) for n in (80, 81, 82, 83)]
    s = segments(pages)
    self.assertEqual([(x["local"], x["numbers"]) for x in s], [(1, [8]), (2, [8]), (3, [8]), (4, [8])])
    self.assertEqual(relations(s, pages), [])

def test_gap_is_not_glued(self):
    s = segments([page(516), fake_page("وَانْتَهَى الْحَدِيثُ", page_id=900)])
    self.assertEqual((s[-1]["open_start"], s[-1]["kind"]), (True, "unnumbered"))
    self.assertEqual({sp[0] for x in s[:-1] for sp in x["spans"]}, {516})
```

- [ ] **Step 2:** Run; expected: FAIL.
- [ ] **Step 3: Implement.** The marker text goes in `marker`, not in `spans`. A marker is inside a quote when `«` outnumbers `»` in the stream from the start of the previous `numbered` segment's chain of continuations up to the marker.
- [ ] **Step 4:** Run; expected: PASS. **Step 5:** Commit `feat: cut pages into segments`.

### Task 5: Reports and narrators (`names.py`, `build.py`, `overrides.jsonl`)

**Files:** Create `names.py`, `overrides.jsonl`, `tests/test_reports.py`; modify `build.py`.

**Interfaces (produces):**
- `names.clean(name: str) -> str`, `names.plain(name: str) -> str`, the same results as `clean_name_in_chain` and `strip_tashkeel` in the backend's `processed_bukhari_podia/preprocess.py` (copy both with a source comment; `clean` also removes `⦗N⦘`).
- `reports(segments, relations, pages, overrides: list[dict]) -> list[dict]`, one per `numbered` or `unnumbered` group joined by accepted relations: `{report_id, book_id, numbers: [int], parts: [{number, local_number, sub, number_printed: int | None, segment_id}], segment_ids, path, text, narrators, flags}`
- `narrators`: unique by `rawi_id` (null ids are never merged), in order of first appearance: `{rawi_id, name_in_chain, name_in_chain_clean, name_in_chain_plain, zone, role, before_text, inherited_from: None, id_status, shamela_id?, suggested_id?, evidence?}`
- CLI `python3 build.py <book> [--review PATH]`. An override applies only to its own `book`.

In the tests, `build(n, overrides=[])` runs segments, relations and reports on one fixture page, `reports_of(p)` does the same on a given page, and `run_build_to_bytes()` runs the CLI on the fixtures into a temporary folder and returns the three gold files joined.

`zone` is `sanad` before the report's first `«`, `matn` after it, `unknown` when there is none. `role` is `book_transmission` for ids `17553` and `5495` in a report that contains `17553`, else `narrator`. `before_text` is the stripped text since the previous link (or the segment start).

- [ ] **Step 1:** Write `overrides.jsonl`:

```json
{"type":"number","book":1681,"page":6042,"marker_index":1,"number":4034,"evidence":"4032 is on page 6041, 4035 on page 6043"}
{"type":"number","book":1681,"page":9852,"marker_index":0,"number":6591,"evidence":"6590 is on page 9851, 6593 on page 9853; 6592 is printed twice"}
{"type":"narrator","book":1681,"page":4511,"shamela_id":"2478","status":"flagged","suggested_id":"2472","evidence":"https://shamela.ws/book/1673/3246"}
{"type":"narrator","book":1681,"page":3780,"shamela_id":"6006","status":"flagged","suggested_id":null,"evidence":"https://shamela.ws/book/1673/2835"}
{"type":"narrator","book":1681,"page":1158,"shamela_id":"2478","status":"flagged","suggested_id":"2472","evidence":"rule stated at https://shamela.ws/book/1673/7306"}
{"type":"narrator","book":1681,"page":8021,"shamela_id":"2478","status":"flagged","suggested_id":"2472","evidence":"rule stated at https://shamela.ws/book/1673/7306"}
{"type":"narrator","book":1681,"page":10388,"shamela_id":"13316","status":"flagged","suggested_id":null,"evidence":"profile gives death in 284-287 AH, long after al-Bukhari"}
```

- [ ] **Step 2: Write the failing tests**

```python
def test_name_forms(self):
    for raw, cleaned, bare in [("(1)يَحْيَى بْنُ بُكَيْرٍ", "يَحْيَى بْنُ بُكَيْرٍ", "يحيى بن بكير"),
                               ("اللَّيْثُ،", "اللَّيْثُ", "الليث"), ("سُفْيانُ(2)", "سُفْيانُ", "سفيان")]:
        self.assertEqual((clean(raw), plain(clean(raw))), (cleaned, bare))

def test_report_516(self):
    [r] = build(516)
    self.assertEqual(r["numbers"], [299, 300, 301])
    self.assertEqual([n["rawi_id"] for n in r["narrators"]], ["5178", "2472", "6361", "128", "710", "3026"])
    self.assertEqual({n["zone"] for n in r["narrators"]}, {"sanad"})
    self.assertEqual(plain(r["narrators"][1]["before_text"]), "قال: حدثنا")

def test_report_119(self):
    numbered, other = build(119)
    self.assertEqual(numbered["narrators"][1]["name_in_chain_clean"], "مُحَمَّدُ بْنُ الْحَسَنِ الْوَاسِطِيُّ")
    self.assertEqual([n["rawi_id"] for n in other["narrators"]], ["17553", "5495", "4210", "2472", "2956", "5361"])
    self.assertEqual([n["role"] for n in other["narrators"][:3]], ["book_transmission", "book_transmission", "narrator"])

def test_overrides_keep_the_printed_value(self):
    second = build(6042, OVERRIDES)[1]
    self.assertEqual((second["numbers"], second["parts"][0]["number_printed"]), ([4034], 3934))
    n = next(n for n in build(4511, OVERRIDES)[0]["narrators"] if n["rawi_id"] == "2478")
    self.assertEqual((n["id_status"], n["suggested_id"]), ("flagged", "2472"))

def test_muslim_report(self):
    [r] = build(100, book=711)
    self.assertEqual((r["numbers"], r["parts"][0]["local_number"]), ([15], 16))
    self.assertEqual([n["rawi_id"] for n in r["narrators"]], ["3889", "5820", "5577", "2638", "3004", "1091"])

def test_placeholder_id_is_null(self):
    [r] = reports_of(fake_page("حَدَّثَنَا امْرَأَةٌ", links=[("2", "امْرَأَةٌ")]))
    n = r["narrators"][0]
    self.assertEqual((n["rawi_id"], n["shamela_id"], n["id_status"]), (None, "2", "unlinked"))

def test_same_input_same_bytes(self):
    self.assertEqual(run_build_to_bytes(), run_build_to_bytes())
```

- [ ] **Step 3:** Run; expected: FAIL. **Step 4:** Implement. `text` is the report's spans joined, page marks removed, whitespace collapsed. A `status: "corrected"` override moves the page id to `shamela_id` and puts `suggested_id` in `rawi_id`; `flagged` leaves `rawi_id` as printed. **Step 5:** Run; expected: PASS. **Step 6:** Commit `feat: build reports with narrator lists`.

### Task 6: Checks and the review sheet (`check.py`)

**Files:** Create `check.py`, `tests/test_check.py`; modify `build.py` (`--review`); delete `shamela_fetch.py`.

**Interfaces (produces):**
- `check_page(html: str, page: dict, segments: list[dict]) -> list[str]`
- `check_numbers(segments, overrides) -> list[str]`
- `check_links(pages, segments, relations) -> list[str]`: printed-page markers increase within a part; every relation points at existing segments and following relations never returns to its start.
- CLI `python3 check.py <book>`: prints one line per problem, exit code 1 if any.

`check_page` compares against a second, independent reading of the raw HTML (regular expressions, not `parse.py`): link ids in order; non-space characters of `body + footnotes` equal the tag-stripped `div.nass` without `btn_tag` anchors and `anchor` spans; every non-space body character lies in exactly one segment span or marker; the special-number field equals the page's first printed number when it has one. `check_numbers` works inside a run of consecutive pages. For markers without a local number, each number is the previous one + 1, or a repeat with a meem. For the two-number form, the local number is the previous one + 1, or 1 under a new kitab, and the number never goes down.

- [ ] **Step 1: Write the failing tests**

```python
def test_clean_page_passes(self):
    self.assertEqual(check_page(html(516), page(516), segments([page(516)])), [])

def test_lost_link_is_reported(self):
    p = page(516); p["links"].pop()
    self.assertIn("links", " ".join(check_page(html(516), p, segments([p]))))

def test_uncovered_text_is_reported(self):
    self.assertIn("uncovered", " ".join(check_page(html(516), page(516), segments([page(516)])[:-1])))

def test_muslim_local_numbers(self):
    s = segments([page(n, 711) for n in (80, 81, 82, 83)])
    self.assertEqual(check_numbers(s, []), [])
    s[1]["local"] = 9
    self.assertIn("local", " ".join(check_numbers(s, [])))

def test_relation_cycle_is_reported(self):
    s = segments([page(516)]); r = relations(s, [page(516)])
    r.append({"from": s[0]["segment_id"], "to": s[2]["segment_id"], "type": "continues_matn"})
    self.assertIn("cycle", " ".join(check_links([page(516)], s, r)))

def test_misprint(self):
    s = segments([page(6042)])
    self.assertIn("3934", " ".join(check_numbers(s, [])))
    self.assertEqual(check_numbers(s, OVERRIDES), [])
```

- [ ] **Step 2:** Run; expected: FAIL. **Step 3:** Implement. **Step 4:** Run all tests; expected: PASS.
- [ ] **Step 5:** `--review` writes one block per report: numbers, path, text, then one line per narrator with id, zone, role and status. Every Arabic line starts with an Arabic character.
- [ ] **Step 6:** For books 711 and 1681 run `parse.py <book>`, `build.py <book> --review data/gold/shamela_v2/<book>/review.md` and `check.py <book>` over the fetched pages. Record the check output as it is; do not add overrides to silence it. The 711 review sheet is what AK reviews.
- [ ] **Step 7:** Compare Bukhari pages 13, 119, 516, 6042 and 9852 with the draft expected output in `docs/research/2026-11-26-muhaddith-review.md` and write every difference to `docs/research/milestone-2-differences.md`. Expected and not to be fixed here: no borrowed chains, no cut at "قال: وسمعت", no unlinked names.
- [ ] **Step 8:** Delete `shamela_fetch.py`; commit `feat: check layers and write the review sheet`.

---

## After this plan (one plan each, written after the review)

1. **Milestone 3:** first the references that Muslim uses instead of repeating a matn ("بمثله", "بنحو حديثهم", "بهذا الإسناد"), and chains split at `(ح)`, including a chain told inside a story (page 80), where `zone` is wrong today. Then borrowed chains and their cut points (including cuts inside a paragraph), follow-ups and wording variants; **unlinked names entering `narrators[]` with `rawi_id: null`**; chains with transmission forms and parallel narrators; the report's `connection` status; automatic narrator flags, which must find the five known wrong links without the overrides.
2. **Milestone 4:** whole book (Muslim: 9,037 page ids, about 7.5 hours at 3 s each plus narrators, across several runs), number exception list, review queue size, comparison with the three second-opinion sources (ask before downloading any, naming file and size).

## Needs a person (not code)

- A message to the Shamela project asking permission to use page text and narrator data in an app.
- A qualified hadith specialist to approve the gold set and every id or connection correction.
