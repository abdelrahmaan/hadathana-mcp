"""A fake Hadathna API for the tool tests, answering with the recorded v3 responses.

The MCP server only talks to the REST API, so the tests replace the
API with an `httpx.MockTransport`: no server, no database, no network.
"""

import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from mcp import Client

from hadathna_mcp.server import create_server

FIXTURES = Path(__file__).parent / "fixtures"


def recorded(name: str) -> dict:
    """One response, recorded from the real /api/v3 endpoint."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


# The paths the tools call, each with the response the real API gave for it.
RECORDED = {
    "/api/v3/hadiths": "v3_hadiths_search.json",
    "/api/v3/hadiths/4": "v3_hadith_4.json",
    "/api/v3/hadiths/221": "v3_hadith_221.json",
    "/api/v3/narrators": "v3_narrators_search.json",
    "/api/v3/narrators/55": "v3_narrator.json",
    "/api/v3/narrators/55/biography": "v3_biography.json",
    "/api/v3/topics": "v3_topics.json",
}

RESPONSES = {path: recorded(name) for path, name in RECORDED.items()}

# The endpoints that page: the fake API slices items by skip/limit and keeps the
# recorded total, as the real API does.
PAGED = {"/api/v3/hadiths", "/api/v3/narrators"}

# FastAPI's 422 body, in its real list shape, for `Path(ge=1)` on
# /api/v3/narrators/{narrator_id}. The tools refuse an id below 1 themselves, so
# this mirrors the API for a caller that skips that check.
VALIDATION_DETAIL = {
    "detail": [
        {
            "type": "greater_than_equal",
            "loc": ["path", "narrator_id"],
            "msg": "Input should be greater than or equal to 1",
            "input": "0",
            "ctx": {"ge": 1},
        }
    ]
}

Handler = Callable[[httpx.Request], httpx.Response]


def answer(request: httpx.Request) -> httpx.Response:
    """Answer the v3 endpoints the server uses, the way the real API does."""
    path = request.url.path
    if path in RESPONSES:
        body = RESPONSES[path]
        if path in PAGED:
            skip = int(request.url.params.get("skip", 0))
            limit = int(request.url.params.get("limit", 20))
            body = {**body, "items": body["items"][skip : skip + limit]}
        return httpx.Response(200, json=body)

    parts = path.strip("/").split("/")
    if path.startswith("/api/v3/hadiths/"):
        number = int(parts[-1])
        return httpx.Response(
            404, json={"detail": f"No entry holds hadith number {number}."}
        )
    if path.startswith("/api/v3/narrators/"):
        narrator_id = int(parts[3])
        if narrator_id < 1:
            return httpx.Response(422, json=VALIDATION_DETAIL)
        if parts[-1] == "biography":
            detail = f"No biography for narrator_id {narrator_id}."
        else:
            detail = f"No narrator has narrator_id {narrator_id}."
        return httpx.Response(404, json={"detail": detail})
    return httpx.Response(404, json={"detail": "Not found."})


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def requests() -> list[httpx.Request]:
    """Every request the server sent to the fake API, in order."""
    return []


@pytest.fixture
def connect(requests: list[httpx.Request]):
    """Open an MCP client on a server whose API is `handler` (the fake API by default).

    The mode is al-Bukhari unless a test asks for nine: these are the 0.2.2 tool tests,
    and CI runs the same suite under HADATHNA_CORPUS=nine too.
    """

    def _connect(handler: Handler = answer, *, mode: str = "bukhari") -> Client:
        def recording(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return handler(request)

        http = httpx.AsyncClient(
            transport=httpx.MockTransport(recording), base_url="http://api.test"
        )
        return Client(create_server(http, mode=mode))

    return _connect
