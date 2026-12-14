# Deploy: the hosted MCP endpoint

`hadathna-mcp` runs as one small container behind the Traefik that already runs on
the VPS. It publishes no port; Traefik reaches it over the `n8n_default` network and
terminates TLS. The container holds no secret: it reads the public Hadathna API over
HTTPS and needs nothing else.

Two environments share the machine, each its own container and router:

| | dev | prod |
|---|---|---|
| URL | `https://mcp-dev.hadathana.app/mcp` | `https://mcp.hadathana.app/mcp` |
| API | `https://api-dev.hadathana.app` | `https://api.hadathana.app` |
| Site in `page_url` | `https://dev.hadathana.app` | `https://www.hadathana.app` |
| Compose project | `hadathna-mcp-dev` | `hadathna-mcp-prod` |
| Env file | `deploy/dev.env` | `deploy/prod.env` |

## Before the first run

1. DNS: an `A` record for `mcp.hadathana.app` and one for `mcp-dev.hadathana.app`,
   both pointing at the VPS.
2. The Traefik on the VPS already has an entrypoint named `websecure`, a certificate
   resolver named `mytlschallenge`, and the Docker network `n8n_default`. This compose
   file assumes those three names; change them in one place if yours differ.
3. The build pulls the `uv` image from `ghcr.io` and the packages from PyPI, so the
   VPS needs outbound network while it builds; the container itself needs only the
   API's host over HTTPS.

## Run it

From the repository root on the VPS. `deploy/posthog.env` is gitignored and must exist
(empty means no analytics); it holds `POSTHOG_PROJECT_TOKEN=` and `POSTHOG_HOST=` for the
PostHog project that receives each tool call:

```bash
# dev
docker compose -p hadathna-mcp-dev --env-file deploy/dev.env --env-file deploy/posthog.env -f deploy/docker-compose.yml build
docker compose -p hadathna-mcp-dev --env-file deploy/dev.env --env-file deploy/posthog.env -f deploy/docker-compose.yml up -d

# prod
docker compose -p hadathna-mcp-prod --env-file deploy/prod.env --env-file deploy/posthog.env -f deploy/docker-compose.yml build
docker compose -p hadathna-mcp-prod --env-file deploy/prod.env --env-file deploy/posthog.env -f deploy/docker-compose.yml up -d
```

The project name keeps the two apart: without `-p`, both would be the same stack and
the second `up` would replace the first. The `-f` path is stable, so an alias helps:

```bash
alias mcp-dev='docker compose -p hadathna-mcp-dev --env-file deploy/dev.env --env-file deploy/posthog.env -f deploy/docker-compose.yml'
alias mcp-prod='docker compose -p hadathna-mcp-prod --env-file deploy/prod.env --env-file deploy/posthog.env -f deploy/docker-compose.yml'
```

## Check it

```bash
curl -fsS https://mcp-dev.hadathana.app/health
# {"status":"ok","version":"0.3.0","corpus":"nine"}
# a non-200 body ({"status":"unavailable",...}) means the startup probe of /api/v4 failed

# one request, no session: stateless mode needs no handshake first
curl -sS https://mcp-dev.hadathana.app/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | head -c 200

# the server's own Host check, from inside the container: 421 for any other name
docker exec -i hadathna-mcp-prod python - <<'PY'
import urllib.error
import urllib.request

request = urllib.request.Request(
    "http://127.0.0.1:8765/mcp",
    data=b"{}",
    headers={"Content-Type": "application/json", "Host": "evil.example"},
)
try:
    urllib.request.urlopen(request)
except urllib.error.HTTPError as error:
    print(error.code)  # 421
PY
```

Through Traefik a foreign `Host` never reaches the container at all: the router rule
is `Host(...)`, so Traefik answers 404 first. The server's 421 is the second lock.

`docker compose ... ps` shows the container as `healthy`; if it is not, `logs -f` says
why (usually the API URL or an unreachable Traefik network).

## What each setting does

`deploy/dev.env` and `deploy/prod.env` hold no secrets, so both are committed.

| Variable | Use |
|---|---|
| `CONTAINER_NAME` | `docker ps` name: `hadathna-mcp-dev` / `hadathna-mcp-prod` |
| `MCP_IMAGE` | Local image tag the stack builds |
| `MCP_ROUTER` | Traefik router, service and middleware prefix (`mcp-dev`, `mcp-prod`) |
| `MCP_HOST` | The hostname Traefik routes, and the one the server accepts |
| `MCP_MIDDLEWARES` | Middleware list on the router; dev adds `-noindex` |
| `HADATHNA_ALLOWED_HOSTS` | Left unset on the VPS: Traefik routes only `MCP_HOST`, and the package check would refuse a hosted client that sends an `Origin` header. Set it only when the server is exposed without such a proxy. |
| `HADATHNA_API_URL` | The Hadathna API the tools read |
| `HADATHNA_SITE_URL` | Site used for `page_url` in results |
| `HADATHNA_CORPUS` | `bukhari` (the default; leave it unset) or `nine`: the corpus this server serves. `nine` probes `/api/v4/collections` once at startup and logs its `build_id`; prod leaves it unset, dev sets `nine`. |
| `MCP_SESSION_PER_MINUTE` | Requests a client IP (or session, when stateful) may make in a minute; default `100` |
| `MCP_SESSION_PER_DAY` | The same over a UTC day; default `5000` |
| `MCP_LIMITS_ENABLED` | `true` (default); `false` turns the server's own limits off |
| `MCP_LIMITS_EXEMPT_CIDRS` | Client-address CIDRs that skip the counters; Anthropic + OpenAI egress ranges |

So no Host or Origin check runs in the container: Traefik routes only `MCP_HOST` to it.
A browser page could call the endpoint too; it serves only public, read-only data, and
the per-IP rate limit applies to it as to anyone.

Inside the container the server listens on `0.0.0.0:8765` (`HADATHNA_HTTP_HOST` in the
compose file) with 16 tool calls at once by default (`HADATHNA_MAX_CONCURRENT`); a call
that waits more than 10 seconds for one of those slots is told to retry.

The HTTP transport is stateless and answers with JSON, not an SSE stream: nothing is
kept between requests, so a restart or a second replica costs a client nothing, and no
proxy has to hold a stream open. `GET /mcp` answers 405 (the protocol's way to say the
server opens no stream), so an idle GET cannot hold one of the 32 in-flight slots. A
stateless server issues no `Mcp-Session-Id`, so the request limits count against the
client address instead (see [The limits](#the-limits) below).

## The limits

### In the server, per client IP

`POST /mcp` is counted in fixed windows: 100 requests a minute and 5,000 in a UTC day per
client IP (per issued session if the server is ever run stateful). The counters live in
the process — the container is read-only and writes nothing — cover one replica, and start
at zero on every restart. A request over a limit is answered before the MCP app sees it:
HTTP 429, `Retry-After` with the seconds to the window's end, and a JSON-RPC error
carrying the request's own `id`:

```json
{"jsonrpc":"2.0","id":1,"error":{"code":-32000,"message":"بلغت حد الاستخدام: 100 طلب في الدقيقة؛ … The limit is 100 requests a minute; it resets at 12:01 UTC."}}
```

`GET /health`, and every path other than `POST /mcp`, pass untouched: the healthcheck can
never be limited.

**The header is the key only on a stateful server.** This one runs
`stateless_http: True` (`run_options()` in `src/hadathna_mcp/server.py`), so the SDK issues
no `Mcp-Session-Id` and a client sends none. The key is the client address:
`X-Real-Ip` from Traefik, else the last `X-Forwarded-For` entry, else the socket peer. A
stateless server also ignores a `Mcp-Session-Id` a client sends, because no such session
exists and a new invented value per request would reset the count.

That is the right unit for the interactive clients: Claude Code, Cursor and Codex call
from the user's own address, so one address is one user. claude.ai and ChatGPT are the
exception — their users arrive from a few shared egress addresses, where one address is
many people — so those ranges go in `MCP_LIMITS_EXEMPT_CIDRS` and skip both counters.
Traefik's 300-a-minute per-address ceiling still applies to an exempt address.

`MCP_LIMITS_EXEMPT_CIDRS` is comma-separated IPv4 and IPv6 CIDRs; a bare address is its
own `/32` or `/128`. It is matched against the same `X-Real-Ip` Traefik writes, so a caller
cannot put itself in an exempt range by sending the header. The committed value holds
Anthropic's outbound ranges and OpenAI's ChatGPT-connector ranges, both from the vendors'
official pages (the env files name the URLs and the read date); refresh the OpenAI part when
its file changes, and never add a guessed or third-party list. A malformed entry stops the
server at startup.

The settings, set in `deploy/dev.env` and `deploy/prod.env`:

| Variable | Default | Use |
|---|---|---|
| `MCP_SESSION_PER_MINUTE` | `100` | Requests one client IP (or session, when stateful) may make in a minute |
| `MCP_SESSION_PER_DAY` | `5000` | The same over a UTC day; the counter resets at `00:00 UTC` |
| `MCP_LIMITS_ENABLED` | `true` | `false` turns the server's own limits off; Traefik's stay |
| `MCP_LIMITS_EXEMPT_CIDRS` | Anthropic + OpenAI egress | Client-address CIDRs that skip both counters, such as the AI platforms' egress ranges |

### At Traefik, per client IP

These are labels on the service in `deploy/docker-compose.yml`, per environment:

- **Rate limit per client IP** — 300 requests a minute, burst 100. Deliberately
  generous: claude.ai and ChatGPT call from their own servers, so one IP is many
  people. A tighter limit would cut off every user of one assistant at once.
- **In-flight requests** — 32 at a time for the whole router. `sourceCriterion`
  is the `X-Mcp-Bucket` header, which a middleware just before it sets to one
  constant, so this is global, not per client. It bounds how many requests can be open on the endpoint at once; of
  those, the server then runs at most 16 tool calls.

### The real client IP

Traefik's limiter picks its source with `sourceCriterion`; with none set it uses the
request's remote address (`ipStrategy.depth=0`, the default). That is the real client
here, because Traefik is the edge: DNS points both names straight at the VPS and no CDN
or load balancer sits in front of it. No `ipStrategy` is needed, and adding one would be
wrong: there is no hop to count back through.

The container's key is safe for the same reason. Traefik deletes `X-Real-Ip` and every
`X-Forwarded-*` header from a request whose peer it does not trust, writes `X-Real-Ip`
from the connection it accepted, and appends that same address to the end of
`X-Forwarded-For` while proxying. So a client cannot choose either header through this
setup; the server reads `X-Real-Ip` first and the last forwarded entry second. (The delete
is in `pkg/middlewares/forwardedheaders/forwarded_header.go`, Traefik v3.5.)

Two things change together if a proxy or CDN is ever put in front, or every client shares
one bucket:

- **Traefik's limiter:** set `sourceCriterion.ipStrategy.excludedIPs` to the proxy's
  ranges, so it takes the first address the proxy did not write. Prefer that to `depth`:
  Traefik's docs note that, at rate-limit time, the connecting hop has not been appended
  to `X-Forwarded-For` yet (Traefik appends it while proxying, after the middleware), so
  counting that hop in `depth` selects the wrong entry.
- **The container:** add the proxy to `forwardedHeaders.trustedIPs`, or Traefik keeps
  treating the proxy's address as the client. That also lets the proxy's own `X-Real-Ip`
  through, so it must carry the client's address rather than pass along the client's own
  header. If the proxy writes no `X-Real-Ip`, Traefik fills it from the proxy's address
  and the last forwarded entry is the proxy too: the server's key then becomes one bucket
  for everyone behind the CDN until the server learns to skip trusted hops.

Source: Traefik's RateLimit reference, read 2026-12-05:
<https://doc.traefik.io/traefik/reference/routing-configuration/http/middlewares/ratelimit/>.

## Updating

```bash
git pull
mcp-prod build
mcp-prod up -d
```

Prod builds from `main` in `~/Projects/hadathna-mcp-dev`. Dev runs a branch ahead of `main` (the nine books,
spec 013), so it builds from its own worktree, `~/Projects/hadathna-mcp-nine`, and never moves prod's checkout:

```bash
cd ~/Projects/hadathna-mcp-nine
git pull                       # the branch dev runs
cp -n ../hadathna-mcp-dev/deploy/posthog.env deploy/   # once
mcp-dev build
mcp-dev up -d
curl -fsS https://mcp-dev.hadathana.app/health   # {"status":"ok","version":"0.3.0","corpus":"nine"}
```

The server keeps no session state, so `up -d` drops no conversation: a client's next
request is a fresh one and works against the new container. The request counters are in
memory too, so they start at zero with the new process.

## The API's internal network

The MCP reaches the API only over an internal Docker network the API's compose creates (no Traefik on
it, no route out), by the API's alias there; the API trusts that network's range alone for its
per-IP limit, so the MCP's users are limited by Traefik in front of the MCP, not lumped into one IP.

| | dev | prod |
|---|---|---|
| Network (`MCP_INTERNAL_NETWORK`) | `hadathana-mcp-dev-internal`, 10.77.1.0/24 | `hadathana-mcp-prod-internal`, 10.77.2.0/24 |
| API alias (`HADATHNA_API_URL`) | `http://hadathana-api-dev-internal:8001` | `http://hadathana-api-prod-internal:8000` |
| API setting | `RATE_LIMIT_TRUSTED_CIDRS=10.77.1.0/24` | `RATE_LIMIT_TRUSTED_CIDRS=10.77.2.0/24` |

Dev is in the backend's `docker-compose.devvps.yml`. Prod needs the same block in its
`docker-compose.prod.yml` before the prod endpoint starts; start the API first so the network exists.
