"""How the HTTP server is exposed: its address, the hosts it answers, and its limits.

Every setting has a default that is right for a laptop, so `hadathana-mcp --http`
with no environment listens on 127.0.0.1 only; the container sets the four
HADATHNA_* variables that widen it (see deploy/docker-compose.yml).
"""

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

HTTP_HOST = "127.0.0.1"  # no auth: never listen beyond this machine unless asked
HTTP_PORT = 8765  # clear of the API's 8000 (prod) and 8001 (dev)
MAX_CONCURRENT = 16  # tool calls running at once, across every client
SLOT_WAIT_SECONDS = 10.0  # how long a call may wait for a slot before it is refused

BUSY_MESSAGE = (
    "الخادم مشغول الآن؛ أعد المحاولة بعد قليل. "
    "The server is busy right now; try again in a moment."
)


def http_host() -> str:
    """The address to listen on: HADATHNA_HTTP_HOST, or this machine only."""
    return os.environ.get("HADATHNA_HTTP_HOST", "").strip() or HTTP_HOST


def http_port() -> int:
    """The port to listen on: HADATHNA_HTTP_PORT, or 8765."""
    port = _whole_number("HADATHNA_HTTP_PORT", HTTP_PORT)
    if port > 65535:
        raise ValueError(f"HADATHNA_HTTP_PORT must be a port, not {port}.")
    return port


def max_concurrent() -> int:
    """How many tool calls may run at once: HADATHNA_MAX_CONCURRENT, or 16."""
    return _whole_number("HADATHNA_MAX_CONCURRENT", MAX_CONCURRENT)


def _whole_number(name: str, default: int) -> int:
    """A positive integer from the environment, or `default` when it is unset."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ValueError(f"{name} must be a whole number, not {raw!r}.") from None
    if value < 1:
        raise ValueError(f"{name} must be at least 1, not {value}.")
    return value


def allowed_hosts() -> list[str]:
    """HADATHNA_ALLOWED_HOSTS as host names; empty when unset.

    A value written with the package's own port wildcard, `host:*`, is kept as
    the bare name: `transport_security()` adds the wildcard back.
    """
    raw = os.environ.get("HADATHNA_ALLOWED_HOSTS", "")
    hosts = (host.strip().lower() for host in raw.split(","))
    return [host[:-2] if host.endswith(":*") else host for host in hosts if host]


def transport_security() -> TransportSecuritySettings | None:
    """The package's Host check, narrowed to HADATHNA_ALLOWED_HOSTS.

    None when the variable is unset: the mcp package then applies its own default
    (localhost only when the host is localhost, no check otherwise), which is the
    behaviour every install had before this setting existed.

    Each host is allowed with and without a port, because Traefik forwards the
    Host header as the client sent it.
    """
    hosts = allowed_hosts()
    if not hosts:
        return None
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[*hosts, *(f"{host}:*" for host in hosts)],
    )


class Slots:
    """A cap on tool calls in flight, each waiting at most `wait` seconds for a slot.

    One instance per process, so the cap covers every session and every replica
    keeps its own; a call that cannot get a slot in time is told to come back
    rather than queued behind an unbounded number of others.
    """

    def __init__(
        self, limit: int = MAX_CONCURRENT, wait: float = SLOT_WAIT_SECONDS
    ) -> None:
        self._free = asyncio.Semaphore(limit)
        self._wait = wait

    @asynccontextmanager
    async def hold(self) -> AsyncIterator[None]:
        """Hold a slot for the block, or raise ToolError when none frees up in time."""
        acquired = False
        try:
            async with asyncio.timeout(self._wait):
                await self._free.acquire()
                acquired = True
        except TimeoutError:
            if acquired:  # the timeout landed on the boundary, after the slot came free
                self._free.release()
            raise ToolError(BUSY_MESSAGE) from None
        try:
            yield
        finally:
            self._free.release()
