"""The one place the server talks to the Hadathna REST API."""

import logging
import os
from contextvars import ContextVar
from importlib.metadata import PackageNotFoundError, version
from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from . import corpus

DEFAULT_API_URL = "https://api.hadathana.app"  # the public API; dev sets HADATHNA_API_URL
TIMEOUT_SECONDS = 10.0
UNAVAILABLE = (
    "خدمة حدّثنا غير متاحة الآن؛ أعد المحاولة بعد قليل. "
    "The Hadathna service is unavailable right now; try again in a moment."
)

logger = logging.getLogger("hadathna_mcp")


def package_version() -> str:
    """The installed package's version, or 0.0.0 when the metadata is missing."""
    try:
        return version("hadathana-mcp")
    except PackageNotFoundError:
        return "0.0.0"


# The API counts usage per version and tool (app/mcp_usage.py); nothing else is sent.
# The version stays the first token of the User-Agent, and the corpus follows a space,
# so the API's `^hadathna-mcp/(\S+)` reads the version whatever the mode appends.
def user_agent(mode: str) -> str:
    """`hadathna-mcp/<version> corpus=<mode>`, sent with every API call."""
    return f"hadathna-mcp/{package_version()} corpus={mode}"


# The reader's address on the hosted server, set per HTTP request (server.with_reader_ip).
# Sent as X-MCP-Client-IP so the API counts readers, not this container; the API takes
# the header only from its trusted private network. Unset over stdio: the API sees the
# reader's own address there.
READER_IP: ContextVar[str | None] = ContextVar("reader_ip", default=None)


def api_url() -> str:
    """The API's base URL, from HADATHNA_API_URL, or the public API's."""
    return os.environ.get("HADATHNA_API_URL", DEFAULT_API_URL).rstrip("/")


def new_http_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=api_url(), timeout=TIMEOUT_SECONDS)


class HadathnaAPI:
    """Reads JSON from the API and turns its failures into errors the model can read."""

    def __init__(self, http: httpx.AsyncClient, mode: str | None = None) -> None:
        self._http = http
        self.mode = mode or corpus.mode()

    async def _send(
        self, path: str, *, tool: str, params: dict[str, Any]
    ) -> httpx.Response:
        """GET `path` with the params that are not None, naming the tool and the reader."""
        sent = {key: value for key, value in params.items() if value is not None}
        headers = {"User-Agent": user_agent(self.mode), "X-MCP-Tool": tool}
        if reader := READER_IP.get():
            headers["X-MCP-Client-IP"] = reader
        try:
            return await self._http.get(path, params=sent, headers=headers)
        except httpx.TransportError as error:
            # The address and the error stay in the server's log; the model reads why not.
            logger.warning(
                "api unreachable: %s %s (%s)", self._http.base_url, path, type(error).__name__
            )
            raise ToolError(UNAVAILABLE) from error

    async def get(self, path: str, *, tool: str, **params: Any) -> dict[str, Any] | None:
        """GET `path` for `tool` with the params that are not None; None on a 404."""
        response = await self._send(path, tool=tool, params=params)
        if response.status_code == 404:
            return None
        if response.status_code >= 500:
            logger.warning("api answered %s for %s", response.status_code, path)
            raise ToolError(UNAVAILABLE)
        if response.is_error:
            raise ToolError(
                f"The Hadathna API answered {response.status_code} for {path}"
                f"{_detail(response)}."
            )
        return response.json()

    async def read(self, path: str, *, tool: str, **params: Any) -> dict[str, Any]:
        """GET a /api/v4 route: every failure carries the API's own sentence.

        A 404 on the nine books is a fact about the data — "no hadith carries number
        … in …" — never an absence to hide, so its `detail` reaches the model the way
        a 422's does (spec 013 §Errors). A 503 keeps the API's reason after the retry
        line, and a body that is not JSON is the address's problem, not the model's.
        """
        response = await self._send(path, tool=tool, params=params)
        if response.is_error:
            raise ToolError(_refusal(response, path))
        try:
            return response.json()
        except ValueError:
            logger.error(
                "the API at %s answered %s without JSON", self._http.base_url, path
            )
            raise ToolError(UNAVAILABLE) from None

    async def get_page(self, path: str, *, tool: str, **params: Any) -> dict[str, Any]:
        """GET a list route, which always exists: a 404 means the API is the wrong one."""
        page = await self.get(path, tool=tool, **params)
        if page is None:
            logger.error(
                "the API at %s has no %s: HADATHNA_API_URL must serve /api/v3",
                self._http.base_url,
                path,
            )
            raise ToolError(UNAVAILABLE)
        return page


# The 503 sentences the backend's v4 gate writes (app/routers/v4.py): JAMI_OFF,
# BUILD_NOT_READY and GRAPH_NOT_LOADED. Nothing else from a 5xx is passed on.
SAFE_503 = ("The nine-book API is off", "The nine-book Gold build is not ready", "The narrator graph is not loaded")


def _refusal(response: httpx.Response, path: str) -> str:
    """A failed /api/v4 read, in the API's own words where it gave any.

    A 503 keeps its reason after the retry line; a 404 and a 422 read as the status
    and the API's sentence about the request, which is the one the model acts on.
    """
    if response.status_code >= 500:
        reason = _reason(response)
        # Only the v4 gate's own 503 sentences reach the model; any other 5xx text
        # (a traceback, a proxy page) stays in the server's log.
        if response.status_code == 503 and reason.startswith(SAFE_503):
            return f"{UNAVAILABLE} ({reason})"
        logger.warning("api %s on %s: %s", response.status_code, path, reason[:300])
        return UNAVAILABLE
    return (
        f"The Hadathna API answered {response.status_code} for {path}"
        f"{_detail(response)}."
    )


def _reason(response: httpx.Response) -> str:
    """The API's own reason from its `detail`, without its closing full stop."""
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        return ""
    if isinstance(detail, str):
        text = detail
    elif isinstance(detail, list):
        text = "; ".join(_validation_item(item) for item in detail)
    else:
        return ""
    return text.rstrip(".")


def _detail(response: httpx.Response) -> str:
    """The API's own reason (FastAPI's `detail`), when it gave one.

    Most errors carry a string. A 422 carries a list, whose items read
    "field: reason", joined by "; ".
    """
    reason = _reason(response)
    return f": {reason}" if reason else ""


def _validation_item(item: Any) -> str:
    """One item of a 422 `detail`: "field: reason", without its query/path source."""
    if not isinstance(item, dict):
        return str(item)
    location = ".".join(
        str(part) for part in item.get("loc", ()) if part not in ("query", "path")
    )
    reason = item.get("msg", "")
    return f"{location}: {reason}" if location else reason
