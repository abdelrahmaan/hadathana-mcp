# Semantic search in the MCP: who pays, and how (label: wayfinder:grilling)

## Question

How does the MCP answer by meaning: (a) the server embeds the query (no rerank) and the project pays, behind a per-IP
limit; (b) the user's own Cohere key on the user's machine (ADR 0002); (c) sign-in with a Hadathana account and the
site's credits; (d) keyword only. Blocked by: Remote clients, Search cost.

## Resolution (2026-11-26, orchestrator after a debate with an infrastructure reviewer) — CLOSED, one item AK's

- A backend endpoint serves the MCP's meaning search: dense (embed-v4.0) + BM25 in Qdrant, fused, NO rerank; the
  query is embedded server-side; identical normalized queries are cached; a persistent monthly counter (Mongo) is
  checked before each embed call and, past the cap, the endpoint answers from BM25 alone and says so.
- **Embeds stay OFF until AK says yes** (his standing rule on spending; ADR 0002 records his earlier refusal). The
  question: «Cohere embeds for MCP search, hard cap 200,000 a month (≈ $1.20), then BM25 only: yes or no?». Until
  then the endpoint runs BM25 only ($0). Ideally a separate Cohere key, so the MCP's bill is traceable.
- The MCP tool `search_hadiths_by_meaning` tells the model to write the query in Arabic (BM25 cannot match English
  against Arabic text, and the fallback depends on it); results are compact (entry summary, numbers, page_url).
- Rerank only if a 40-query gold set (20 Arabic, 20 English, known hadith numbers) shows recall@10 improve by more
  than 10 points; that eval costs well under $1 and needs AK's yes too.
- The bring-your-own-key path of ADR 0002 is dropped: nobody holds a Cohere key, and it earns nothing.
