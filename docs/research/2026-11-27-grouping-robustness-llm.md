# Grouping, robustness and the place of an LLM (2026-11-27)

Inputs: the owner's Bukhari notes (7 cases), three reviews run in parallel (an AI in a hadith
specialist's role, a robustness engineer, an LLM engineer), a blind probe on four models, and an
attack on the merged design by DeepSeek. Scratch scripts and full reports stayed in the session
scratchpad; the numbers below are the ones that matter. Bukhari = book 1681, pages 1-960 contiguous
when measured; Muslim = 711, complete.

## New defects found (measured)
- Hadith #173 exists only in the footnote of page 311 (body is dots), with `inr://man-N` links that
  `parse.py` and `check.py` do not read. No report holds it; check says only "174 after 172".
- Page 387: an unnumbered "- حدثنا خالد" chain with 4 links became `chapter_text`; in no report.
- #570 ends "قلت لعطاء." and #571 continues it: a full stop does not prove a sentence ended.
- Narrators are de-duplicated per report, so a narrator repeated in a report is dropped
  (19 Bukhari reports, 966 Muslim).
- The flat narrator list joins (ح) branches and follow-up chains into false teacher/student pairs
  ((ح) inside 1,129 Muslim reports; 37 Muslim reports carry 84 linked narrators after the matn).
- 69 of 579 Bukhari reports have follow-ups, mu'allaqat or author comments glued after the matn.

## Robustness (mutation test, pages 500-559, 71 one-way HTML mutations)
53 silent, 18 caught. Reformatting every number marker removed 33 of 34 reports with
"0 problems". Deleting any page is silent (`check.py` resets at a page gap). Renaming the narrator
profile label writes an empty `narrators.jsonl` with exit code 0. A drift sample must hash the book
text region only: whole-page HTML changes between fetches (Cloudflare tokens).

## Blind probe (16 neighbour pairs: 8 joins, 7 ordinary neighbours, 1 ambiguous)
| Model | Join decisions | Quote copied exactly | Same, ignoring diacritics |
|---|---|---|---|
| Haiku | 14/15 (missed 3->4) | 1/16 | 16/16 |
| Sonnet | 15/15 | 3/16 | 16/16 |
| DeepSeek | 15/15 | 1/16 | 16/16 |
GLM timed out at 20 minutes with no answer. 15/15 on a hand-picked set is a probe, not a licence
(95% lower bound about 82%). Models judge joins well and do not copy vocalised Arabic exactly.

## Decision
- No LLM per hadith. Rules own text boundaries; an LLM may only propose relations for detector-picked
  candidates, outputting references (ids, a boundary index, page narrator ids) plus a quote that code
  verifies against the source after removing diacritics and tatweel. A person accepts each proposal
  into `overrides.jsonl`. Used only after a qualified person labels a gold set and the model beats the
  rules-only baseline on its held-out half. Pydantic AI is not used (needs Python 3.11, and its retry
  loop hides failures); the pipeline stays 3.9 stdlib.
- Unit = riwaya: one chain with its (ح) branches, plus its own matn or a reference to another.
  Narrators are ordered chain steps, never de-duplicated. Units also come from titles, notes, author
  comments and footnotes that hold a chain. Numbers and (م) are tags.
- Hadith = riwayas joined by relations: continues (incl. a sentence cut by a number), borrows_chain
  (with cut point), refers_matn, tahwil, follow_up. One primary grouping signed by a qualified person.
- Case 7 (906 -> 907) cannot be found by a local rule: an override with evidence, printed order kept.
- Fail-closed checks: allowed tags, classes and link forms; every link reaches a unit or is listed with
  a reason; declared page range contiguous and `next_page_id` = id + 1; a profile that fails to parse
  is an error; unmatched overrides are reported. Counts per error class are expectations to review,
  not gates.
- Book differences move into a per-book profile; a book without one is refused. The Bukhari detector
  flags 11.6% of Bukhari reports but 52% of Muslim's, so conventions do not transfer.

## Fail-closed checks, first run (2026-11-27, plan `docs/superpowers/plans/2026-11-27-fail-closed-checks.md`)
- 711, all 9,037 pages: 56 problems, as before plus 1 narrator outside a report (page 79). The
  special-number rule adds none.
- 1681, 3,427 pages parsed while the pull runs: 5 pages with an unknown link form (`inr://man-N`);
  18 narrator links in headings, chapter text, author comments or al-Firabri's additions, in no
  report; 5 hadiths printed only in a footnote, body a row of dots: 173, 646, 758, 1030, 1712.
  The missing-page lines are pages not pulled yet.
- Mutations on a copy of pages 500-559: every marker reformatted now gives 182 problems (was 0);
  a deleted page is named (was silent).
- The special-number field on a page with no marker names the hadith whose text runs on, often
  earlier than the last printed number: only a number ahead of the last one is a problem.

## Disagreements for a qualified person
- 8802-8804: the hadith-specialist review says the fragment "وزادني أحمد: حدثنا" opens #5879's chain
  (the number is printed mid-chain) rather than ending #5878; the owner reads one hadith.
- 12-13: #3 is Aisha's narration, #4 Jabir's: two hadiths, #4 borrowing the chain up to Ibn Shihab.
- 393 (م) is Anas's own answer (mawquf): a separate riwaya linked to 392, not merged.
- (م) means "no number of its own, filed under the previous number" and covers four different
  relations in pages 1-960; it never means "same hadith" or "Sahih Muslim".
