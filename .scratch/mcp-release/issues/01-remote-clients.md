# Remote clients: what claude.ai, Claude Desktop and ChatGPT require of a remote MCP (label: wayfinder:research)

## Question

Can claude.ai custom connectors, Claude Desktop and ChatGPT connect to a remote Streamable HTTP MCP server with no
authentication, today? If yes, any requirement (HTTPS, CORS, origin checks, a manifest). If no, what minimum auth
(OAuth 2.1 + dynamic client registration?) each needs. What the MCP spec 2025-11-25 says about auth for remote servers.

## Resolution (2026-11-26, research, sources read that day) — CLOSED

All three clients connect to a remote, authless Streamable HTTP server today:
- claude.ai web and Desktop: custom connector, Authentication «No sign in»; Free, Pro, Max, Team, Enterprise (Free:
  one custom connector); Anthropic's cloud connects, so the server must be public HTTPS on port 443.
  https://support.claude.com/en/articles/11175166-getting-started-with-custom-connectors-using-remote-mcp
- Claude Code: `claude mcp add --transport http hadathna <url>`; asks for login only on a 401/403.
  https://code.claude.com/docs/en/mcp
- ChatGPT: developer mode / plugins accept «No authentication» (SSE and streaming HTTP), but only on Business and
  Enterprise/Edu (Pro read/fetch only; Plus unconfirmed; Free and Go not); ChatGPT cannot send API keys, so any auth
  must be OAuth 2.1 + PKCE. https://developers.openai.com/api/docs/guides/developer-mode ,
  https://help.openai.com/en/articles/12584461
- MCP spec 2025-11-25: «Authorization is OPTIONAL»; once used, OAuth 2.1 + RFC 9728 + PKCE S256 + RFC 8707.
  https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization
- Microsoft Learn MCP and DeepWiki run authless and free; Context7 authless with an optional key for higher limits.

Implication: an authless endpoint reaches every client with no OAuth server to build; return no 401/403 and serve
no /.well-known/oauth-protected-resource, or Claude Code starts an OAuth flow.
