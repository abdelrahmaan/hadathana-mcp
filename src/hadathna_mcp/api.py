"""The one place the server talks to the Hadathna REST API."""

import os
from importlib.metadata import PackageNotFoundError, version
from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError

DEFAULT_API_URL = "https://api.hadathana.app"  # the public API; dev sets HADATHNA_API_URL
TIMEOUT_SECONDS = 10.0


def package_version() -> str:
    """The installed package's version, or 0.0.0 when the metadata is missing."""
    try:
        return version("hadathna-mcp")
    except PackageNotFoundError:
        return "0.0.0"


# Sent with every call so the API can count usage per version and tool; nothing else.
USER_AGENT = f"hadathna-mcp/{package_version()}"


def api_url() -> str:
    """The API's base URL, from HADATHNA_API_URL, or the public API's."""
    return os.environ.get("HADATHNA_API_URL", DEFAULT_API_URL).rstrip("/")


def new_http_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=api_url(), timeout=TIMEOUT_SECONDS)


class HadathnaAPI:
    """Reads JSON from the API and turns its failures into errors the model can read."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def get(self, path: str, *, tool: str, **params: Any) -> dict[str, Any] | None:
        """GET `path` for `tool` with the params that are not None; None on a 404."""
        sent = {key: value for key, value in params.items() if value is not None}
        headers = {"User-Agent": USER_AGENT, "X-MCP-Tool": tool}
        try:
            response = await self._http.get(path, params=sent, headers=headers)
        except httpx.TransportError as error:
            raise ToolError(
                f"The Hadathna API is not reachable at {self._http.base_url} "
                f"({type(error).__name__}). Try again later."
            ) from error
        if response.status_code == 404:
            return None
        if response.is_error:
            raise ToolError(
                f"The Hadathna API answered {response.status_code} for {path}"
                f"{_detail(response)}."
            )
        return response.json()

    async def get_page(self, path: str, *, tool: str, **params: Any) -> dict[str, Any]:
        """GET a list route, which always exists: a 404 means the API is the wrong one."""
        page = await self.get(path, tool=tool, **params)
        if page is None:
            raise ToolError(
                f"The API at {self._http.base_url} has no {path} (404). "
                "HADATHNA_API_URL must point at a Hadathna API that serves /api/v3."
            )
        return page


def _detail(response: httpx.Response) -> str:
    """The API's own reason (FastAPI's `detail`), when it gave one.

    Most errors carry a string. A 422 carries a list, whose items read
    "field: reason", joined by "; ".
    """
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
    return f": {text.rstrip('.')}" if text else ""


def _validation_item(item: Any) -> str:
    """One item of a 422 `detail`: "field: reason", without its query/path source."""
    if not isinstance(item, dict):
        return str(item)
    location = ".".join(
        str(part) for part in item.get("loc", ()) if part not in ("query", "path")
    )
    reason = item.get("msg", "")
    return f"{location}: {reason}" if location else reason
