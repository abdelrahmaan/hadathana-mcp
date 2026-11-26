# What qaf.ai's MCP does today: live semantic retrieval, price (label: wayfinder:research)

## Question

AK (2026-11-26): what exactly qaf.ai/mcp does, whether its embeddings/semantic retrieval are live and return data,
and whether it is free now. Probe what is reachable without an account; separate verified from stated.

## Resolution (2026-11-26) — CLOSED

- Endpoint api.qaf.ai/mcp, stateless Streamable HTTP, OAuth with a Qaf account (PKCE, DCR, DPoP), no API key, guests
  refused. Probe: initialize and tools/list without a token answer 401 with protected-resource metadata. 3 tools:
  search (passages + volume/page citation), fetch (passage ± neighbours), lookup_catalog (books/authors).
- Corpus: Shamela via Turath.io, ~8,500 books; the unit is a book passage — no hadith record, no isnad, no narrator
  entities or grades. Arabic text; English queries reach only the semantic side.
- Semantic: docs state hybrid semantic+keyword with rerank; model not named. Live retrieval cannot be seen without an
  account (unknown, not verified).
- Price: "currently free to use, with usage limits"; docs: 2,500 searches a week on every plan "as an introductory
  offer", no end date stated anywhere (no "two months"); help centre: 200 Free / 1,000 Pro / 2,500 Max after launch.
  60 req/min. Chat app Pro $19.99/mo, Max $49.99/mo; MCP searches are separate.
- Strengths to match: Arabic page at /ar/mcp, agent-ready docs (llms.txt, .md pages), mock chat demo, 6 use cases,
  3-step setup. Our edge: no sign-up, hadith-level records with isnad, narrators and verdicts.
- Sources: docs.qaf.ai/mcp, /mcp/tools, /mcp/authentication, /library, /api/rate-limits; help.qaf.ai/connections;
  qaf.ai/mcp FAQ; qaf.ai/terms (probing beyond discovery is forbidden; we stopped at discovery).
