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

- [Tool fit](issues/05-tools-fit.md): chain summary + "narrator from X" rule, biography token budget keeping verdicts, page_url to our site, version, a separate meaning-search tool, additive-only from v0.2.0.
- [Remote clients](issues/01-remote-clients.md): claude.ai (Free included), Claude Code and ChatGPT (Business/Enterprise) all take an authless remote server; auth is optional in the spec.

## Not yet specified

- How usage is counted and shown (the `X-MCP-Tool` header exists on branch feat-usage-headers, not on main).
- Listing beyond the official registry (Claude's connector directory, ChatGPT apps, Cursor directory).
- MCP prompts/resources (e.g. a "research a hadith" prompt) once the tools are settled.

## Out of scope

- Other collections (Muslim, Quran, tafsir): the data has Sahih al-Bukhari only.
