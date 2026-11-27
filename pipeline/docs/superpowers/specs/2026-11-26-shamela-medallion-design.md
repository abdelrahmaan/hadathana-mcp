# Shamela data pipeline (medallion): design

Date: 2026-11-26. Status: proposed v3, waiting for AK's approval.
v2 replaced "one record per hadith number" after three engineering reviews. v3 adds a hadith-science
review and a prior-art survey:

- `docs/research/2026-11-26-muhaddith-review.md` (an AI agent in a scholar's role, not a scholar)
- `docs/research/2026-11-26-prior-art.md`

## Intent

Pull a hadith book from shamela.ws and produce hadith records, each with its narrators and their
ids, where every value is traceable to a page position and nothing inferred is mixed with what the
page prints.

## Target book

Sahih Muslim, Turkish edition on Shamela (book 711), chosen on 2026-11-26: 18 of 20 random pages
carry narrator links (the other 2 are heading pages), against 0 of 20 in the Abd al-Baqi edition
(book 1727). Its card says Abd al-Baqi's numbers were added. An entry reads `16 - (15)`: 16 counts
entries inside a kitab, 15 is Abd al-Baqi's number and is shared by every route of that hadith.
Several routes in a row can print the same `16 - (15)` (pages 891-892), so `(kitab, local number)`
names an entry of one or more routes, each its own segment, and the number groups entries. Many entries give a chain
and refer back for the matn. Bukhari (1681) pages remain regression fixtures, and the examples
below are from it.

## Goals

- Pulling data is separate from all post-processing.
- Narrator ids come from page links; a mention without a link has `rawi_id: null`.
- A link is Shamela's identification, not the book's text. It can be flagged and, after human
  approval, corrected, with evidence and the original kept.
- A wrong guess is reversible: it lives in a relation, an override or a derived record.
- Every character of every page belongs to exactly one thing.

## Non-goals

- Copying the Podia schema exactly (the `narrators` list keeps its keys; the rest is free).
- Matching ids by name, LLM steps, merging with Podia ids, Mongo loading.
- Judging a narrator or a hadith.

## Layers and scripts

- `fetch.py` (network only) -> bronze: raw HTML.gz per page id and per narrator, fetch log,
  resumable, whole responses only. Every page id in the book's range is fetched; a missing id is a
  failure to retry, never silently skipped. One request at a time with a delay; it backs off on
  429 and 5xx, stops when refused, and never works around a block.
- `parse.py` (offline) -> silver: the page as printed.
- `build.py` (offline) -> gold: segments, relations, reports.
- `check.py` (offline) -> invariants and flags. It never changes data.

## Silver: faithful

- Flat tokenizer over `div.nass[data-page-id]`, not a per-paragraph DOM walk: a narrator link may
  stay open across `</p>` and a printed-page marker (page 119, narrator 5561).
- Tokens with positions: text (with CSS class), narrator link (id, text), paragraph break,
  printed-page marker, footnote (`p.hamesh`). Brackets that mark a variant reading stay in the
  text. Headings are decided in gold, not here.
- Per page: printed page, part, breadcrumb (kitab, bab), Shamela's special-number field
  (`fld_specialNum_top`).
- `narrators.jsonl` as parsed, quotes kept raw under the scholar's heading.
- Check: tokens rebuild the raw text; link count and ids equal raw.

## Gold: three concepts

1. **Segment** (literal). The book is one stream; it is cut only at a number marker, a heading, or
   a new unnumbered chain. `(ح)` never cuts: it starts another chain inside the same segment.
   Kinds: `numbered`, `unnumbered`, `heading`, `chapter_text`, `author_comment`,
   `firabri_addition`, `note`.
2. **Relation** (inference, reviewable). `from`, `to`, `type`, `rule`, `status` (`auto`,
   `needs_review`, `approved`, `rejected`). Types: `continues_matn`, `split_sentence`,
   `borrows_chain` (with the cut point), `refers_matn` (wording or meaning), `follow_up` (with the
   narrator it supports), `ziyada`, `wording_variant`, `repeat_of`.
   Cut point: after `qala X` or `wa-an X` the borrowed chain runs up to and includes X; after
   `wa-bi-isnadih` it runs to the Companion. An unnamed subject always goes to review.
   The chain is never copied into the segment; only the cut point is stored.
3. **Report** (derived, the product, one export row each). The segments joined by accepted
   relations: `numbers[]`, `parts[]` (number -> span), chains, matn spans, `narrators[]`,
   `connection` (`musnad` or `muallaq_candidate`), review flags.

A number is a label, not a key. Asking for number 300 returns its whole report (chain and matn)
with part 300 marked, and says the report carries 299-301. A misprinted number is fixed only by an
override; `number_printed` is kept (page 6042 prints 3934 for 4034).

## Narrators

`narrators[]` keys: `rawi_id`, `name_in_chain`, `name_in_chain_clean`, `name_in_chain_plain`, plus:

- `zone`: `sanad`, `matn` or `unknown` (people named inside the story are not chain narrators).
- `role`: `narrator` or `book_transmission` (Firabri and Bukhari on page 119 are not chain links).
- `before_text`: the printed words before the name (the transmission form, uninterpreted).
- `inherited_from`: segment id or null.
- `id_status`: `page_link`, `unlinked`, `flagged`, `corrected`. `shamela_id` keeps the page's id
  whenever `rawi_id` differs from it; `suggested_id` and `evidence` hold a proposal.

Ids 0, 1 and 2 are placeholders ("a woman", "and others"): the node stays, `rawi_id: null`, and the
placeholder's profile name is never shown. An unlinked name found by rule enters the list with
`rawi_id: null` and a review flag.

Chains (second milestone after narrators): each chain is an ordered path of steps; a step holds one
narrator or several parallel ones, plus the normalised transmission form. `(ح)` chains share a merge
step. No graph library.

## Rules

- Number grammar: digits, ranges (`408 - 409 -`), meem forms (`(م)`, `م (3)`, `(م 1)`), dash
  optional only in listed cases; excludes page markers, footnote refs, chapter numbers. Muslim
  also prints `(3008)` alone at the start of a line (3 or 4 digits) and `a/ b` in either part.
- A marker inside an open quote gives `continues_matn`; so does a bracketed number alone on its
  line unless a new chain follows it.
- A list mark (`•`, `(*)`) in front of a chain word does not hide the new chain.
- Dependent openers (`qala`, `wa`, `fa`, `wa-bi-isnadih`) propose a relation.
- Quoted text (`c2`) is not "the matn". Unsure matn boundary: null plus a review row.
- Review rows point at spans.

## Human review

Machine output is never final for: the cut point when the subject is unnamed, `muallaq` and
connection status, an ambiguous (muhmal) narrator, matn boundaries in framed stories, whose wording
a `(ح)` matn is, number corrections, and any correction of an id. Corrections live in a checked-in
`overrides.jsonl` with the evidence URL. Religious judgements need a qualified person.

## Verification

- Partition: every body character is in exactly one segment, marker or footnote.
- Rebuilding any span from silver equals the stored text; link ids equal raw.
- Number sequence complete and ordered, except a checked-in exception list. In Muslim an earlier
  number may be printed again; only a jump ahead is a problem. The exception list comes with the
  whole-book milestone.
- Special-number field agrees with the numbers found on each page.
- Page markers increase within a part. Relations resolve, no cycles, reruns identical.
- Narrator flags (never changes): a student whose ambiguous teacher resolves to a rare id; a
  narrator with no Taqrib rank in a chain; death dates that cannot meet; "his father" against the
  son's lineage. A generation (tabaqa) check only after chains are split (unsplit: 225 alarms in
  26,967 pairs, mostly chain boundaries).
- Hand-labelled set: pages 13, 16, 17, 119, 184, 186, 332, 386, 387, 516, 689, 753, 818, 1132,
  1133, 2237-2239, 2477, 4526, 6042, 6494, 8603, 8605, 8846, 9409-9410, 9852, 10388,
  10879-10880, 11164, plus 20 random unflagged pages. The muhaddith report drafts the expected
  output for 13, 119, 516, 6042 and 9852; it is a draft until a person approves it.
- Second opinions, offline only, nothing shipped from them: `fawazahmed0/hadith-api` (numbers),
  the LK corpus (matn start; no licence found), the Ifta Sunnah dataset (chains). None is gold.

## Access and rights (checked 2026-11-26)

- `shamela.ws/robots.txt`: `*` is allowed, with `ai-train=no, use=reference`; named training
  crawlers are disallowed. The data is not used to train models.
- The terms page covers only the official MCP server (`https://mcp.shamela.ws`): no bypassing rate
  limits or rebuilding the index around published limits. The pipeline does not use it for bulk
  pulling.
- No reuse licence for page text or narrator data was found. Ask the Shamela project before any of
  it ships in an app.

## Milestones

1. Bronze and silver for the hand-labelled pages; checks pass.
2. Segments, numbers and `narrators[]` for those pages; AK reviews against the draft gold set.
3. Relations, chains and narrator flags; the five known wrong links must be flagged.
4. Whole book: fetch, build, check, review queue sized, second-opinion comparison.

## Later

Marfu'/mawquf, the Companion field, atraf (Tuhfat al-Ashraf), connecting mu'allaq reports from
Taghliq al-Taliq, resolving ambiguous narrators, riwaya differences beyond Shamela's footnotes.

## Evidence

- Card of book 1681: the Sultaniyya edition, with Muhammad Fu'ad Abd al-Baqi's numbers added in
  the margins (re-opened and confirmed).
- 299 pages hold more than one number; 183 more than one marker; 122 range markers; 100 markers
  inside an open quote (old scrape).
- Numbers repeat or misprint (pages 6042, 9852). 11 to 15 numbers missing in the old scrape,
  depending on the grammar; the old scrape lacks 3,497 page ids.
- Wrong links, ids confirmed in the old scrape: 2846 and 2385 (Ibn Hajar names someone else at that
  place, quotes re-opened); 704 and 5370 (against Ibn Hajar's stated rule for al-Firyabi's Sufyan);
  6957 (linked to a man who died about 30 years after al-Bukhari). The cases were picked because
  they looked odd; they say nothing about the error rate.
- 44 links use placeholder ids 0-2.
- Unlinked mentions after a transmission word: rough estimates of 701 to 787. Unvalidated.

## Known defect to remove

`shamela_fetch.py` truncates a link split by a page marker; it is removed once `parse.py` exists.
