"""PostHog analytics: off without a token, and on with one without changing any tool's
schema (PostHog's default would add a required `context` argument to every tool)."""

import httpx
import pytest
from conftest import answer
from mcp import Client
from posthog import Posthog

from hadathna_mcp.server import create_server, posthog_from_env, with_analytics

pytestmark = pytest.mark.anyio


def offline_posthog() -> Posthog:
    return Posthog("phc_test", host="http://127.0.0.1:9", sync_mode=True)


async def schemas(server) -> dict:
    async with Client(server) as client:
        tools = await client.list_tools()
    return {tool.name: tool.input_schema for tool in tools.tools}


async def test_no_token_means_no_client(monkeypatch):
    monkeypatch.delenv("POSTHOG_PROJECT_TOKEN", raising=False)
    assert posthog_from_env() is None
    monkeypatch.setenv("POSTHOG_PROJECT_TOKEN", "  ")
    assert posthog_from_env() is None


async def test_analytics_keeps_every_tool_schema():
    plain = await schemas(create_server(mode="bukhari"))
    instrumented = with_analytics(create_server(mode="bukhari"), offline_posthog(), "bukhari")

    assert await schemas(instrumented) == plain


async def test_a_tool_call_is_captured(monkeypatch):
    client = offline_posthog()
    events: dict[str, dict] = {}
    monkeypatch.setattr(
        client, "capture", lambda event, **kw: events.setdefault(event, kw.get("properties", {}))
    )
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(answer), base_url="http://api.test"
    )

    async with Client(
        with_analytics(create_server(http, mode="bukhari"), client, "bukhari")
    ) as session:
        result = await session.call_tool("list_topics", {})

    assert not result.is_error
    assert list(events) == ["$mcp_tool_call"]
    captured = events["$mcp_tool_call"]
    assert captured["corpus"] == "bukhari", "every event says which corpus it served"
    assert "$mcp_parameters" in captured
    assert "$mcp_response" not in captured
