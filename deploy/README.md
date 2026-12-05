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

From the repository root on the VPS:

```bash
# dev
docker compose -p hadathna-mcp-dev --env-file deploy/dev.env -f deploy/docker-compose.yml build
docker compose -p hadathna-mcp-dev --env-file deploy/dev.env -f deploy/docker-compose.yml up -d

# prod
docker compose -p hadathna-mcp-prod --env-file deploy/prod.env -f deploy/docker-compose.yml build
docker compose -p hadathna-mcp-prod --env-file deploy/prod.env -f deploy/docker-compose.yml up -d
```

The project name keeps the two apart: without `-p`, both would be the same stack and
the second `up` would replace the first. The `-f` path is stable, so an alias helps:

```bash
alias mcp-dev='docker compose -p hadathna-mcp-dev --env-file deploy/dev.env -f deploy/docker-compose.yml'
alias mcp-prod='docker compose -p hadathna-mcp-prod --env-file deploy/prod.env -f deploy/docker-compose.yml'
```

## Check it

```bash
curl -fsS https://mcp-dev.hadathana.app/health
# {"status":"ok","version":"0.2.0"}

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

So no Host or Origin check runs in the container: Traefik routes only `MCP_HOST` to it.
A browser page could call the endpoint too; it serves only public, read-only data, and
the per-IP rate limit applies to it as to anyone.

Inside the container the server listens on `0.0.0.0:8765` (`HADATHNA_HTTP_HOST` in the
compose file) with 16 tool calls at once by default (`HADATHNA_MAX_CONCURRENT`); a call
that waits more than 10 seconds for one of those slots is told to retry.

The HTTP transport is stateless and answers with JSON, not an SSE stream: nothing is
kept between requests, so a restart or a second replica costs a client nothing, and no
proxy has to hold a stream open. `GET /mcp` answers 405 (the protocol's way to say the
server opens no stream), so an idle GET cannot hold one of the 32 in-flight slots.

## The two limits at Traefik

Both are labels on the service in `deploy/docker-compose.yml`, per environment:

- **Rate limit per client IP** — 300 requests a minute, burst 100. Deliberately
  generous: claude.ai and ChatGPT call from their own servers, so one IP is many
  people. A tighter limit would cut off every user of one assistant at once.
- **In-flight requests** — 32 at a time for the whole router. `sourceCriterion`
  is the `X-Mcp-Bucket` header, which a middleware just before it sets to one
  constant, so this is global, not per client. It bounds how many requests can be open on the endpoint at once; of
  those, the server then runs at most 16 tool calls.

## Updating

```bash
git pull
mcp-prod build
mcp-prod up -d
```

The server keeps no session state, so `up -d` drops no conversation: a client's next
request is a fresh one and works against the new container.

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
