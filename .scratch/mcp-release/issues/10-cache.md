# A cache shared by the MCP and the chatbot (label: wayfinder:grilling)

## Question

AK (2026-11-26) asked for a cache service (Redis or other) used by both the MCP and the chatbot. Where do time and
money go per request, which keys repeat across users, and what is the smallest cache that pays: in-process, a
Redis/Valkey container, HTTP caching, or caching whole chatbot answers? Invalidation tied to the data release.

## Resolution (2026-11-26, orchestrator after debating a Plan agent) — CLOSED

No Redis/Valkey: the API runs one uvicorn worker (docker-compose.prod.yml:57) and every data release restarts it,
so an in-process cache is already shared by all requests and invalidates itself; Redis earns its place only when we
go back to several workers (the limiter then needs shared storage too). Built (backend dev d6832db): one
process-wide query-vector cache (app/chatbot/query_vectors.py) keyed by the normalized query, read by both the
chatbot's hadith search (which had none) and the meaning search; float32 storage (~12 MB at 2,000 entries).
Rejected: caching whole chatbot answers (history, tone, credits, the gate and correctness after a release; to save
$0.006). Optional later, after measuring repeats in logs: a rerank LRU; Cache-Control + ETag(build_id) on static GETs.
Security review note: a public caller over the monthly cap could tell whether some chatbot query string is cached
(no user identity attached; queries are written by the model); accepted as low risk.
