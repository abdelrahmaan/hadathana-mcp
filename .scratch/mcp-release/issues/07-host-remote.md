# Host the remote endpoint on the VPS, dev first (label: wayfinder:task)

## Question

Run hadathna-mcp --http behind Traefik at mcp-dev.hadathana.app (then mcp.hadathana.app), with the auth and limits
the Remote endpoint auth ticket decides; verify from claude.ai and Claude Code by URL. Blocked by: Remote endpoint auth.

## Progress (2026-11-26)

Built and running on dev: the container hadathna-mcp-dev on the VPS (branch mcp-tools-fit, deploy/), healthy,
0.2.0, behind Traefik with a per-IP rate limit (300/min, burst 100) and a router-wide in-flight cap of 32 keyed on a
constant header, a 16-call semaphore in the server, stateless JSON Streamable HTTP. It reaches the API only over the
internal network hadathana-mcp-dev-internal (10.77.1.0/24), which the API trusts alone for its per-IP limit
(measured: the API logged the MCP as 10.77.1.3). An MCP session through Traefik on the VPS: initialize, 7 tools,
search_hadiths_by_meaning answered hadiths 1302 and 1283 with dev page_urls.

Open: the DNS record (AK: `vercel dns add hadathana.app mcp-dev A 72.60.222.229`; the permission system refused it to
the agent), then Traefik's certificate, then the test from claude.ai by URL. Prod: the same block in
docker-compose.prod.yml (10.77.2.0/24, alias hadathana-api-prod-internal) and mcp.hadathana.app, with the release.

## Progress (2026-11-26, later)

DNS record added by the agent on AK's request (rec_fc114eefeff50c0732af2f18); Traefik issued the certificate after a
container restart. https://mcp-dev.hadathana.app/mcp answers tools/list (7 tools). Claude Code (Haiku) connected by
URL alone (`type: http`) and answered «فضل الصدقة» with hadith 1420, its chain summary and page link, $0.0086;
the meaning tool reported bm25 mode. Left: claude.ai by URL (AK's account), then prod.

## Progress (2026-12-05)

Prod's block is on the backend branch `feat/mcp-prod-network` (2e48231, from dev): `hadathana-mcp-prod-internal`
10.77.2.0/24 (checked free on the VPS), alias `hadathana-api-prod-internal`, `RATE_LIMIT_TRUSTED_CIDRS=10.77.2.0/24`;
`MCP_EMBEDS_ENABLED` left off in prod (AK's spend). Prod API today (main e4ddcce) has no `/hadiths/by-meaning`; it
comes with the dev release. `mcp.hadathana.app` has no DNS record yet (answers from Vercel). Left, in order: the
backend release (dev → main), PR #2 into main, the A record, then `docker compose -p hadathna-mcp-prod … up -d`.
