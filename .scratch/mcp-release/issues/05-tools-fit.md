# Tool fit: what the six tools return and what to change before release (label: wayfinder:grilling)

## Question

Which tool outputs need changing for models to use them well: the 73 KB biography, source links (bukhari-pedia.net
URLs today vs hadathana.app pages), the empty server version, chain detail in get_hadith (a cheap model missed the
narrator from Umar), a semantic search tool's shape, pagination. Decide the release's tool list and output contract.

## Resolution (2026-11-26, decided by the orchestrator after a debate with a tool-design reviewer) — CLOSED

For the release (v0.2.0, the first public one; nobody has installed 0.1.0, it is not on PyPI):
1. Each Chain gets a `summary` string built from its links only, joined by the transmission words the data holds
   («الحميدي عن سفيان عن … عن علقمة بن وقاص عن عمر بن الخطاب»): no arrows (they flip in RTL), no link the data does
   not have (no «البخاري» or «النبي ﷺ» added). The server instructions add: the narrator from X is the link just
   before X. An eval task asks who narrated «إنما الأعمال بالنيات» from Umar and runs on Haiku too (a measured miss).
2. get_narrator_biography stays within a token budget: short sources whole, long ones cut keeping the end (the jarh
   wa ta'dil verdicts come last in books like Tahdhib al-Kamal), each with `length` and `truncated`; `source=` reads
   one book whole and `offset=` pages it. The budget is set from measured median/p95 lengths, not guessed.
3. `page_url` on each entry (the site's /hadith/{first number}, which lists every entry holding the number) and on
   each narrator (/narrator/{id}); the source `url` stays; the instructions say to cite page_url. The evals' URL
   checks change in the same commit.
4. The package version in initialize (`MCPServer(..., version=…)`).
5. A meaning search is a separate tool `search_hadiths_by_meaning` (any language, same EntrySummary shape, the same
   narrator/book filters), and search_hadiths' zero-results hint points to it; its backend is the «Semantic search in
   the MCP» ticket.
6. Compatibility rule from v0.2.0: additive only (no renames, no removed fields, no new required inputs). Before it,
   get_hadith drops `text`, which repeats sanad + matn.
