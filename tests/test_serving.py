"""The deployed server's settings: its address, its Host check, its slots and /health."""

import asyncio

import httpx
import pytest
from conftest import answer
from mcp import Client
from starlette.testclient import TestClient

from hadathna_mcp import server, serving
from hadathna_mcp.api import package_version
from hadathna_mcp.server import create_server, run_options

pytestmark = pytest.mark.anyio

SETTINGS = (
    "HADATHNA_CORPUS",
    "HADATHNA_HTTP_HOST",
    "HADATHNA_HTTP_PORT",
    "HADATHNA_ALLOWED_HOSTS",
    "HADATHNA_MAX_CONCURRENT",
    "MCP_SESSION_PER_MINUTE",
    "MCP_SESSION_PER_DAY",
    "MCP_LIMITS_ENABLED",
    "MCP_LIMITS_EXEMPT_CIDRS",
)


@pytest.fixture(autouse=True)
def no_settings(monkeypatch):
    """Every test starts from the defaults, whatever the developer's shell holds."""
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)


def http_app():
    """The app `hadathana-mcp --http` serves, minus the uvicorn server around it."""
    _, options = run_options(["--http"])
    return server.http_app(create_server(mode="bukhari"), options)


# --- the address and the limits, from the environment -----------------------


def test_the_address_defaults_to_this_machine():
    assert serving.http_host() == "127.0.0.1"
    assert serving.http_port() == 8765


def test_the_container_sets_the_address(monkeypatch):
    monkeypatch.setenv("HADATHNA_HTTP_HOST", "0.0.0.0")
    monkeypatch.setenv("HADATHNA_HTTP_PORT", "9000")

    assert serving.http_host() == "0.0.0.0"
    assert serving.http_port() == 9000


@pytest.mark.parametrize("raw", ["eighty", "0", "70000"])
def test_an_unusable_port_setting_is_refused(monkeypatch, raw):
    monkeypatch.setenv("HADATHNA_HTTP_PORT", raw)

    with pytest.raises(ValueError, match="HADATHNA_HTTP_PORT"):
        serving.http_port()


def test_the_concurrency_cap_defaults_to_sixteen():
    assert serving.max_concurrent() == 16


@pytest.mark.parametrize("raw", ["lots", "0", "-4"])
def test_an_unusable_cap_is_refused(monkeypatch, raw):
    monkeypatch.setenv("HADATHNA_MAX_CONCURRENT", raw)

    with pytest.raises(ValueError, match="HADATHNA_MAX_CONCURRENT"):
        serving.max_concurrent()


# --- the Host check ---------------------------------------------------------


def test_no_allowed_hosts_leaves_the_packages_default():
    assert serving.transport_security() is None


def test_allowed_hosts_are_split_and_read_with_or_without_a_port(monkeypatch):
    monkeypatch.setenv(
        "HADATHNA_ALLOWED_HOSTS", " mcp.hadathana.app , mcp-dev.hadathana.app "
    )

    security = serving.transport_security()

    assert security.enable_dns_rebinding_protection is True
    assert security.allowed_hosts == [
        "mcp.hadathana.app",
        "mcp-dev.hadathana.app",
        "mcp.hadathana.app:*",
        "mcp-dev.hadathana.app:*",
    ]


def test_a_host_written_with_the_wildcard_is_not_doubled(monkeypatch):
    monkeypatch.setenv("HADATHNA_ALLOWED_HOSTS", "mcp.hadathana.app:*")

    assert serving.transport_security().allowed_hosts == [
        "mcp.hadathana.app",
        "mcp.hadathana.app:*",
    ]


def test_the_transport_refuses_a_host_outside_the_list(monkeypatch):
    monkeypatch.setenv("HADATHNA_ALLOWED_HOSTS", "mcp.hadathana.app")
    app = http_app()

    with TestClient(app, base_url="https://evil.example") as client:
        refused = client.post("/mcp", json={})

    assert refused.status_code == 421


@pytest.mark.parametrize(
    "base_url", ["https://mcp.hadathana.app", "https://mcp.hadathana.app:8443"]
)
def test_the_transport_accepts_each_allowed_host(monkeypatch, base_url):
    monkeypatch.setenv("HADATHNA_ALLOWED_HOSTS", "mcp.hadathana.app")
    app = http_app()

    with TestClient(app, base_url=base_url) as client:
        response = client.post("/mcp", json={})

    assert response.status_code == 400, "past the Host check, the body is just invalid"


# --- /health ----------------------------------------------------------------


def test_health_answers_the_container_healthcheck(monkeypatch):
    # The healthcheck calls 127.0.0.1, which is not the host the proxy forwards,
    # so /health has to sit outside the transport's Host check.
    monkeypatch.setenv("HADATHNA_ALLOWED_HOSTS", "mcp.hadathana.app")
    app = http_app()

    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": package_version(),
        "corpus": "bukhari",
    }


# --- the cap on concurrent tool calls ---------------------------------------


async def test_a_call_that_waits_too_long_for_a_slot_fails_as_busy(monkeypatch):
    monkeypatch.setenv("HADATHNA_MAX_CONCURRENT", "1")
    started = asyncio.Event()

    async def slow_api(request: httpx.Request) -> httpx.Response:
        started.set()
        await asyncio.sleep(0.3)
        return answer(request)

    http = httpx.AsyncClient(
        transport=httpx.MockTransport(slow_api), base_url="http://api.test"
    )
    server = create_server(http, slot_wait=0.05, mode="bukhari")

    async with Client(server) as first, Client(server) as second:
        running = asyncio.create_task(first.call_tool("list_topics"))
        await asyncio.wait_for(started.wait(), 1)

        refused = await second.call_tool("list_topics")
        assert refused.is_error is True
        assert serving.BUSY_MESSAGE in refused.content[0].text
        assert "الخادم مشغول الآن" in refused.content[0].text

        assert (await running).is_error is False
        assert (await second.call_tool("list_topics")).is_error is False, (
            "the slot the first call held is free again"
        )


# --- GET /mcp ---------------------------------------------------------------


def test_get_on_the_endpoint_is_refused_instead_of_held_open():
    """An idle GET would hold a slot of Traefik's in-flight cap until it timed out."""
    with TestClient(http_app(), base_url="http://127.0.0.1:8765") as client:
        refused = client.get("/mcp", headers={"Accept": "text/event-stream"})
        initialized = client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "0"},
                },
            },
            headers={"Accept": "application/json, text/event-stream"},
        )

    assert refused.status_code == 405
    assert refused.headers["allow"] == "POST"
    assert initialized.status_code == 200
