"""Request limits for one client IP: 100 a minute and 5,000 in a UTC day.

The count lives in this process only, so a restart starts every counter at zero
and two replicas would each keep their own; the deployment is one container.
Nothing is written to disk, and no key is logged.

`MCP_LIMITS_EXEMPT_CIDRS` lists shared client addresses — the egress ranges of the
big AI platforms, where one address is many people — that skip both counters.
Traefik's own per-address ceiling still applies to them.

A stateful server issues `Mcp-Session-Id`, and the header it issued is the key.
This server runs stateless, so it issues none: there the key is the client's
address, and a header the client invents changes nothing.

`X-Real-Ip` and the last `X-Forwarded-For` entry are trusted because Traefik, the
only proxy in front, writes both from the address it saw; the first
`X-Forwarded-For` entry is whatever the client invented and is never used.
"""

import json
import math
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from ipaddress import IPv4Network, IPv6Network, ip_address, ip_network
from typing import Any

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from .serving import whole_number

PER_MINUTE = 100
PER_DAY = 5_000
MAX_KEYS = 100_000  # client IPs/sessions tracked; the least recently seen goes first
MAX_BODY = 64 * 1024  # read only for the JSON-RPC id on a refusal
ENDPOINT = "/mcp"
ERROR_CODE = -32000  # the JSON-RPC server-error range

Network = IPv4Network | IPv6Network

MINUTE_MESSAGE = (
    "بلغت حد الاستخدام: {limit:,} طلب في الدقيقة؛ يُصفَّر العدّاد عند {reset} UTC. "
    "The limit is {requests} a minute; it resets at {reset} UTC."
)
DAY_MESSAGE = (
    "بلغت حد الاستخدام: {limit:,} طلب في اليوم؛ يُصفَّر العدّاد عند {reset} UTC. "
    "The limit is {requests} a day; it resets at {reset} UTC."
)

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


@dataclass(frozen=True)
class Limit:
    """The settings, as the environment gives them."""

    per_minute: int = PER_MINUTE
    per_day: int = PER_DAY
    enabled: bool = True
    exempt_cidrs: tuple[Network, ...] = ()


def settings() -> Limit:
    """MCP_SESSION_PER_MINUTE, MCP_SESSION_PER_DAY, MCP_LIMITS_ENABLED, exempt CIDRs."""
    return Limit(
        per_minute=whole_number("MCP_SESSION_PER_MINUTE", PER_MINUTE),
        per_day=whole_number("MCP_SESSION_PER_DAY", PER_DAY),
        enabled=_flag("MCP_LIMITS_ENABLED", True),
        exempt_cidrs=_cidrs("MCP_LIMITS_EXEMPT_CIDRS"),
    )


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    if raw in _TRUE:
        return True
    if raw in _FALSE:
        return False
    raise ValueError(f"{name} must be true or false, not {raw!r}.")


def _cidrs(name: str) -> tuple[Network, ...]:
    """Comma-separated IPv4/IPv6 CIDRs from the environment; empty when unset.

    A bare address is its own /32 or /128, and host bits in a prefix are read as
    the network they sit in; anything that is not an address or a CIDR is refused.
    """
    raw = os.environ.get(name, "").strip()
    if not raw:
        return ()
    networks: list[Network] = []
    for entry in raw.split(","):
        entry = entry.strip()
        if not entry:
            raise ValueError(f"{name} has an empty entry: {raw!r}.")
        try:
            networks.append(ip_network(entry, strict=False))
        except ValueError:
            raise ValueError(
                f"{name} must be comma-separated CIDRs, not {entry!r}."
            ) from None
    return tuple(networks)


@dataclass(frozen=True)
class Refusal:
    """A request over a limit: the wait for `Retry-After`, and why in both languages."""

    retry_after: int
    message: str


@dataclass
class _Count:
    minute: int = 0
    minute_start: int = 0
    day: int = 0
    day_start: int = 0


class Counter:
    """Requests per key, in a fixed minute and a fixed UTC day."""

    def __init__(
        self,
        per_minute: int = PER_MINUTE,
        per_day: int = PER_DAY,
        exempt_cidrs: tuple[Network, ...] = (),
        max_keys: int = MAX_KEYS,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.per_minute = per_minute
        self.per_day = per_day
        self.exempt_cidrs = exempt_cidrs
        self.max_keys = max_keys
        self.clock = clock
        self.counts: dict[str, _Count] = {}

    def __len__(self) -> int:
        return len(self.counts)

    def is_exempt(self, ip: str) -> bool:
        """Whether this client address skips the counters; an unreadable one does not."""
        try:
            address = ip_address(ip)
        except ValueError:
            return False
        return any(
            address.version == network.version and address in network
            for network in self.exempt_cidrs
        )

    def hit(self, key: str) -> Refusal | None:
        """Count one request for `key`, or refuse it with the wait to the reset."""
        now = self.clock()
        minute_start = int(now // 60)
        day_start = int(now // 86_400)
        count = self.counts.pop(key, None)
        if count is None:
            count = _Count(minute_start=minute_start, day_start=day_start)
        self.counts[key] = count  # newest last, so pruning drops the stalest
        if count.minute_start != minute_start:
            count.minute_start, count.minute = minute_start, 0
        if count.day_start != day_start:
            count.day_start, count.day = day_start, 0
        if count.minute >= self.per_minute:
            reset = (minute_start + 1) * 60
            return self._refuse(now, reset, self.per_minute, MINUTE_MESSAGE)
        if count.day >= self.per_day:
            reset = (day_start + 1) * 86_400
            return self._refuse(now, reset, self.per_day, DAY_MESSAGE)
        count.minute += 1
        count.day += 1
        self._prune()
        return None

    def _refuse(self, now: float, reset: float, limit: int, message: str) -> Refusal:
        at = datetime.fromtimestamp(reset, UTC).strftime("%H:%M")
        requests = f"{limit:,} request" + ("" if limit == 1 else "s")
        return Refusal(
            retry_after=max(1, math.ceil(reset - now)),
            message=message.format(limit=limit, requests=requests, reset=at),
        )

    def _prune(self) -> None:
        while len(self.counts) > self.max_keys:
            del self.counts[next(iter(self.counts))]


def client_ip(scope: Scope) -> str:
    """The client's address as Traefik leaves it, never the first forwarded entry.

    Traefik deletes both headers from an untrusted request, sets `X-Real-Ip` from the
    connection it accepted, and appends that address to `X-Forwarded-For`, so the last
    forwarded entry is its word and the ones before it are the client's. The socket peer
    answers only when no proxy wrote either header, as when the container is called from
    inside.
    """
    headers = Headers(scope=scope)
    real = headers.get("x-real-ip", "").strip()
    if real:
        return real
    forwarded = headers.get("x-forwarded-for", "")
    entries = [entry.strip() for entry in forwarded.split(",") if entry.strip()]
    if entries:
        return entries[-1]
    client = scope.get("client")
    return client[0] if client else "unknown"


def session_key(scope: Scope, use_session_header: bool = False) -> str:
    """The bucket a request counts against: its session, else its client address.

    Only a stateful server issues `Mcp-Session-Id`, so only it may trust the
    header; a stateless server that trusted it would let one client reset its own
    count by inventing a new value on every request.
    """
    if use_session_header:
        session = Headers(scope=scope).get("mcp-session-id", "").strip()
        if session:
            return f"session:{session}"
    return f"ip:{client_ip(scope)}"


def wrap(
    app: ASGIApp,
    *,
    stateless: bool,
    config: Limit | None = None,
    clock: Callable[[], float] = time.time,
) -> ASGIApp:
    """Count POST /mcp for `app`, unless MCP_LIMITS_ENABLED turns the limits off."""
    config = config or settings()
    if not config.enabled:
        return app
    counter = Counter(
        config.per_minute,
        config.per_day,
        config.exempt_cidrs,
        clock=clock,
    )
    return Limited(app, counter, use_session_header=not stateless)


class Limited:
    """Refuse a POST /mcp over its limit; every other request passes untouched."""

    def __init__(
        self, app: ASGIApp, counter: Counter, *, use_session_header: bool = False
    ) -> None:
        self.app = app
        self.counter = counter
        self.use_session_header = use_session_header

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not _counted(scope):
            await self.app(scope, receive, send)
            return
        if self.counter.is_exempt(client_ip(scope)):
            await self.app(scope, receive, send)
            return
        refusal = self.counter.hit(session_key(scope, self.use_session_header))
        if refusal is None:
            await self.app(scope, receive, send)
            return
        await _refuse(receive, send, refusal)


def _counted(scope: Scope) -> bool:
    """Only a JSON-RPC POST to the endpoint counts; /health and GET never do."""
    return (
        scope["type"] == "http"
        and scope["method"] == "POST"
        and scope["path"].rstrip("/") == ENDPOINT
    )


async def _refuse(receive: Receive, send: Send, refusal: Refusal) -> None:
    body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": await _request_id(receive),
            "error": {"code": ERROR_CODE, "message": refusal.message},
        },
        ensure_ascii=False,
    ).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 429,
            "headers": [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"retry-after", str(refusal.retry_after).encode()),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


async def _request_id(receive: Receive) -> Any:
    """The refused request's JSON-RPC id when its body can be read, else null."""
    chunks: list[bytes] = []
    size = 0
    while True:
        message = await receive()
        if message.get("type") != "http.request":
            return None
        chunk = message.get("body", b"")
        size += len(chunk)
        if size > MAX_BODY:
            return None
        chunks.append(chunk)
        if not message.get("more_body"):
            break
    try:
        payload = json.loads(b"".join(chunks))
    except ValueError:
        return None
    return payload.get("id") if isinstance(payload, dict) else None
