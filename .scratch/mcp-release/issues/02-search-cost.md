# Search cost: what one semantic search costs us, with and without rerank (label: wayfinder:research)

## Question

Per query, in USD, from current official pricing and our own code: Cohere embed (the model the backend uses for
queries) and Cohere rerank (the model and how many documents are reranked). Which of the backend's search paths
(/search/semantic, the chatbot's hadith_search) embeds, which reranks. What a keyword/BM25-only path costs. Projected
monthly cost at 1k, 10k and 100k MCP searches.

## Resolution (2026-11-26, research) — CLOSED

Both backend search paths (/search/semantic and the chatbot's hadith_search) embed the query with embed-v4.0 and
rerank 20 candidates with rerank-multilingual-v3.0 (app/chatbot/retriever.py:119-149); no path skips the rerank.
Cohere's pricing page lists neither model (read 2026-11-26); secondary sources give embed ≈ $0.12/1M tokens and
rerank ≈ $2/1,000 searches. Per query: embed + hybrid, no rerank ≈ $0.000006 ($0.60 per 100k); with that rerank
≈ $0.002 ($200 per 100k); BM25 only $0 (local fastembed). The real figures come from the Cohere bill (spec 005 T1,
still open). The trial key allows 1,000 calls a month and no production use.
