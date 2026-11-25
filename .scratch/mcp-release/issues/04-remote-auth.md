# Remote endpoint auth: authless with limits, or OAuth like qaf (label: wayfinder:grilling)

## Question

Does mcp.hadathana.app take connections with no sign-in (per-IP limit), or require a Hadathana account through OAuth
2.1? Blocked by: Remote clients, Semantic search in the MCP.

## Resolution (2026-11-26, orchestrator after a debate with an infrastructure reviewer) — CLOSED

No auth. OAuth only when legitimate traffic hits the global limit daily, or a directory we want requires it.
Isolation and limits ship with the endpoint, not after it:
- its own container (CPU and memory caps); it reaches only the public API over HTTPS, holding no database
  credentials, so Mongo and Qdrant stay behind the API and its rate limiter;
- a global cap on concurrent requests, timeouts on every API call, a response-size cap;
- per-IP limits generous (claude.ai and ChatGPT call from their own servers, so all their users share a few IPs:
  a tight per-IP limit would be a global one), plus a per-session limit;
- no 401/403 and no /.well-known/oauth-protected-resource, so Claude Code never starts an OAuth flow;
- Cloudflare in front later, if DNS moves there.
