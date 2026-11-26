# Map: Hadathana MCP in production (label: wayfinder:map)

## Destination

The Hadathana MCP ships with the next production release: anyone can add it to Claude (claude.ai, Desktop, Code),
ChatGPT, Codex or Cursor in under a minute, by a URL or a package; it answers by meaning, not only by exact words;
hadathana.app/mcp explains it better than qaf.ai/mcp; and a Claude session is shown using it end to end.

## Notes

- Owner AK delegated decisions (2026-11-26): the orchestrator decides after debating a subagent, records the
  debate in the ticket. Execution is carried into this map: once a ticket decides, the orchestrator builds it through
  the engineering loop (OpenCode lanes, review, commit), dev first.
- Facts measured 2026-11-26: the server runs (6 tools, stdio and Streamable HTTP, protocol 2025-11-25), its 69 tests
  pass, every tool answers on prod and dev in < 1.3 s, and a Claude Code session (Haiku) answered through it for
  $0.0025. Not on PyPI (404); the GitHub repo is private; no remote endpoint exists. `get_narrator_biography`
  returns 73 KB for one narrator. The server reports no version.
- Prior decision: backend `docs/adr/0002-distribution-remote-authless-plus-local-package.md` (PyPI + registry first,
  then an authless remote endpoint with a per-IP limit; semantic search on the user's own key, because AK will not pay
  for Cohere calls made for users). This map may supersede it, with reasons.
- Competitor read 2026-11-26 (qaf.ai/mcp, docs.qaf.ai/mcp): remote Streamable HTTP at api.qaf.ai/mcp, OAuth 2.1 with
  dynamic client registration (no API key), 3 tools (hybrid semantic+keyword search with rerank, fetch, catalog
  lookup) over 8,000+ books, 2,500 searches a week free "as an introductory offer", 60 requests a minute, raw passages
  returned (the model writes the answer), English-only marketing page with a khutbah chat demo and use-case cards.
- Skills: grilling + domain-modeling (decisions), research (facts), bwk-engineering-loop / opencode-delegate (build).

## Decisions so far

- [What qaf.ai's MCP does today](issues/09-qaf-facts.md): OAuth account required, book passages from Shamela, no isnad or narrators; free "introductory offer" of 2,500 searches/week, no end date stated; live semantic retrieval unverifiable without an account.
- [A cache shared by the MCP and the chatbot](issues/10-cache.md): no Redis; one in-process query-vector cache shared by both (built); no whole-answer caching.
- [The /mcp page, redesigned](issues/11-mcp-page-v2.md): built on dev — chain-into-assistant hero, animated real demo, connect in a minute.
- [Hadathana's overall user journey](issues/12-site-journey.md): ten frictions fixed this release; meaning search on the site waits on embeddings.
- [The page hadathana.app/mcp](issues/08-mcp-page.md): built on dev, Arabic first, worked example, setup per client, FAQ with answers.
- Built since (execution under the map's Notes): v0.2.0 tools (chain summary, biography budget, page_url, version), search_hadiths_by_meaning over a new API endpoint (BM25 now, embeds off until AK's yes), the remote endpoint running on dev behind Traefik ([Host the remote endpoint](issues/07-host-remote.md) waits on one DNS record).
- [Search cost](issues/02-search-cost.md): embed without rerank ≈ $0.60 per 100k queries, rerank ≈ $200 per 100k, BM25 $0 (secondary prices; the bill decides).
- [Semantic search in the MCP](issues/03-semantic-in-mcp.md): backend dense+BM25, no rerank, cached, capped by a persistent counter; embeds OFF until AK says yes to a 200k/month (≈ $1.20) cap; Arabic queries; BYOK dropped.
- [Remote endpoint auth](issues/04-remote-auth.md): no auth; own container, no DB credentials, global concurrency cap, timeouts, response cap, generous per-IP limits.
- [Tool fit](issues/05-tools-fit.md): chain summary + "narrator from X" rule, biography token budget keeping verdicts, page_url to our site, version, a separate meaning-search tool, additive-only from v0.2.0.
- [Remote clients](issues/01-remote-clients.md): claude.ai (Free included), Claude Code and ChatGPT (Business/Enterprise) all take an authless remote server; auth is optional in the spec.

## Not yet specified

- Future plan (AK 2026-11-26): paid tiers for the MCP/API like qaf.ai's (Free/Pro/Max) but with a higher quota at the
  same prices; needs accounts or keys for MCP, metering, and billing — after launch and real usage numbers.
- More collections from Shamela or open datasets (AK wants all hadith data): licence and source research running.

- Which embedding model (research 2026-11-26: Qwen3-Embedding-8B via API scores best on Arabic MIRACL 79.2 vs Cohere
  v4 75.1, ~$0.06/month at the cap; gemini-embedding-001 78.8; self-host embeddinggemma-300m $0). Needs a 50–100
  query eval on our corpus before switching, and AK's yes on any spend.
- Meaning search on the site itself, and «روايات أخرى لهذا الحديث» on the hadith page.

- The 40-query gold set and the rerank decision (after AK's yes on spending).

- How usage is counted and shown (the `X-MCP-Tool` header exists on branch feat-usage-headers, not on main).
- Listing beyond the official registry (Claude's connector directory, ChatGPT apps, Cursor directory).
- MCP prompts/resources (e.g. a "research a hadith" prompt) once the tools are settled.

## Out of scope

- Other collections (Muslim, Quran, tafsir): the data has Sahih al-Bukhari only.
