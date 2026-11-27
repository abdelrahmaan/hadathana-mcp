# Fail-closed checks Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `check.py` and `parse.py` fail loudly on the losses that pass silently today.

**Architecture:** New check functions in `check.py`, each a pure function over pages, segments and
overrides that returns problem lines; `main()` adds them. `parse.py` stops writing an empty
narrator file. Reading footnote links, ordered chain steps, riwaya units and the per-book profile
are later plans: this one only makes the losses visible, so those plans have a measure.

**Tech Stack:** Python 3.9 standard library, `unittest`.

**Spec:** `docs/research/2026-11-27-grouping-robustness-llm.md` (Decision: fail-closed checks).

## Global Constraints

- Python 3.9, standard library only. No network: tests and checks read saved pages only.
- Never run `fetch.py` while the owner's pull runs.
- A check reports; it never changes data. Problems print one per line; exit code 1 if any.

## Measured inventory (2026-11-27, all saved pages, book text region only)

| | 711 (9,037 pages) | 1681 (3,339 pages) |
|---|---|---|
| tags | p, span, a, hr, br | same |
| classes | span: anchor, c2, c4, c5, special, `text-gray fa fa-copy`; a: `btn_tag btn btn-sm`; p: hamesh | same |
| href forms | `#pN`, `https://shamela.ws/narrator/N` | same, plus `inr://man-N` (26) |
| `next_page_id` | id+1 on every page but the last | same |

## Review Focus

- A page whose numbers were all reformatted: no marker, so no number check fires; the
  special-number check (Task 4) must still see that a new number starts there.
- A deleted page in the middle of a book: Task 3 must report it, not reset.
- A narrator link inside a heading, note or chapter text: Task 2 must name the page and kind.
- `inr://man-N` links are flagged by Task 1 until a later plan reads them.
- An override whose page is parsed but whose link or marker is gone: Task 5 reports it.

---

### Task 1: Unknown markup in the book text

**Files:** Modify `check.py` (`check_page`); Test `tests/test_check.py`; add fixture
`tests/fixtures/1681-311.html.gz` (copied from `data/bronze/1681/pages/311.html.gz`).

- [ ] Test `test_unknown_link_form_is_reported`: `check_page` on page 311 includes a line with
  `inr://man-` and `unknown link`.
- [ ] Test `test_unknown_tag_is_reported`: page 516 with `<li>x</li>` inserted in the book text
  reports `unknown tag li`; a new class on a span reports `unknown class`.
- [ ] Implement: allow-lists `TAGS`, `CLASSES` (tag, class string), `HREFS` (regexes) from the
  inventory above; checked on the raw book text before buttons are removed.
- [ ] Existing clean-page tests still pass; commit.

### Task 2: Every narrator link reaches a report

**Files:** `check.py` new `check_reach(pages, segments) -> list`; test; fixture
`tests/fixtures/1681-387.html.gz`.

- [ ] Test: page 387 reports `narrator` and `chapter_text`; page 516 reports nothing.
- [ ] Implement: for each link, the segment whose span holds its start; a kind outside
  `build.CHAINS` or no segment is a problem line naming page, link id and kind.
- [ ] Wire into `main()`; commit.

### Task 3: No page missing from the run

**Files:** `check.py` new `check_pages(pages) -> list`; test.

- [ ] Test: fake pages 1, 2, 4 report `page 3 missing`; a page whose `next_page_id` is not id+1
  reports it.
- [ ] Implement; wire into `main()`; commit.

### Task 4: The special number sees a hadith with no marker

**Files:** `check.py` new `check_special(pages, segments) -> list`; test.

- [ ] Test: page 311 (special 173, no marker, previous number 172) is reported; page 516 is not.
- [ ] Implement: walking pages in order with the last printed number; a page without a marker
  whose special number is not the last number is a problem. Pages with markers stay with the
  existing check.
- [ ] Wire; commit.

### Task 5: Overrides that match nothing

**Files:** `check.py` new `check_overrides(pages, segments, overrides) -> list`; test.

- [ ] Test: a narrator override for page 4511 with an id not linked there is reported; the real
  overrides on their fixture pages are not. A number override whose marker index is past the
  page's markers is reported.
- [ ] Implement for the parsed pages of the checked book only; wire; commit.

### Task 6: An unreadable narrator profile is an error

**Files:** `parse.py` `main()`; test in `tests/test_parse.py` through a `--data` copy in a temp dir.

- [ ] Test: a temp data dir with one profile that has no `الاسم` label: `parse.main` exits 1 and
  does not replace an existing `narrators.jsonl`.
- [ ] Implement; commit.

### Task 7: Measure on both books

- [ ] Run parse, build, check on 711 and 1681; record per-check counts in the spec's research note
  (a dated line), and the full suite result.
