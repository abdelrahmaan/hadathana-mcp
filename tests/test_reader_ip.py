"""Over HTTP, every API call names its reader (X-MCP-Client-IP), so the API counts
readers instead of the one container address they all arrive from."""

import httpx
from conftest import answer
from starlette.testclient import TestClient

from hadathna_mcp.server import create_server, http_app, run_options

HEADERS = {"Accept": "application/json, text/event-stream", "X-Real-Ip": "198.51.100.7"}
CALL = {
    "jsonrpc": "2.0",
    "id": 2,
    "method": "tools/call",
    "params": {"name": "list_topics", "arguments": {}},
}
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}


def serve(sent: list[httpx.Request]) -> TestClient:
    def recording(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return answer(request)

    api = httpx.AsyncClient(transport=httpx.MockTransport(recording), base_url="http://api.test")
    _, options = run_options(["--http"])
    return TestClient(
        http_app(create_server(api, mode="bukhari"), options),
        base_url="http://127.0.0.1:8765",
    )


def test_an_http_tool_call_sends_the_readers_address():
    sent: list[httpx.Request] = []
    with serve(sent) as client:
        client.post("/mcp", json=INITIALIZE, headers=HEADERS)
        response = client.post("/mcp", json=CALL, headers=HEADERS)

    assert response.status_code == 200
    assert sent, "the tool call reached no API"
    assert {request.headers.get("x-mcp-client-ip") for request in sent} == {"198.51.100.7"}


def test_a_stdio_call_sends_no_reader_address(connect, requests):
    import anyio

    async def call():
        async with connect() as client:
            await client.call_tool("list_topics", {})

    anyio.run(call)
    assert requests
    assert all("x-mcp-client-ip" not in request.headers for request in requests)
