"""The corpus mode: bukhari (the default, 0.2.2) or nine, and the nine-mode probe.

`HADATHNA_CORPUS` is read once at startup. In nine mode the server GETs
/api/v4/collections once, logs its build_id, publishes the nine nine-book tools
(013 T11, 014 M1) and never falls back to /api/v3; if that probe fails the server
still runs, and /health says so with a non-200.
"""

import logging
import os
import subprocess
import sys

import httpx
import pytest
from mcp import Client
from starlette.testclient import TestClient

from hadathna_mcp import corpus, server
from hadathna_mcp.api import package_version
from hadathna_mcp.server import create_server, http_app, run_options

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

PROBE = "/api/v4/collections"
BUILD_ID = "corpus@2026-12-12"


@pytest.fixture(autouse=True)
def no_settings(monkeypatch):
    """Every test starts from the defaults, whatever the developer's shell holds."""
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)


def probe_answers(request: httpx.Request) -> httpx.Response:
    """The fake API's probe: /api/v4/collections names the Gold build."""
    if request.url.path == PROBE:
        return httpx.Response(200, json={"build_id": BUILD_ID, "items": []})
    return httpx.Response(404, json={"detail": "Not found."})


def unreachable(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("connection refused", request=request)


def server_error(request: httpx.Request) -> httpx.Response:
    return httpx.Response(503, json={"detail": "the database is not ready"})


def not_found(request: httpx.Request) -> httpx.Response:
    return httpx.Response(404, json={"detail": "Not Found"})


def not_json(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, text="<html>a proxy's error page</html>")


def serve(mode: str, handler=probe_answers) -> tuple[TestClient, list[httpx.Request]]:
    """The app `hadathana-mcp --http` serves in `mode`, and every API request it sent."""
    sent: list[httpx.Request] = []

    def recording(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return handler(request)

    http = httpx.AsyncClient(
        transport=httpx.MockTransport(recording), base_url="http://api.test"
    )
    _, options = run_options(["--http"])
    app = http_app(create_server(http, mode=mode), options)
    return TestClient(app, base_url="http://127.0.0.1:8765"), sent


def health(corpus_mode: str, handler=probe_answers) -> tuple[httpx.Response, list]:
    client, sent = serve(corpus_mode, handler)
    with client:
        response = client.get("/health")
    return response, sent


# --- the mode, from HADATHNA_CORPUS -----------------------------------------


def test_the_corpus_defaults_to_bukhari():
    assert corpus.mode() == "bukhari" == corpus.BUKHARI


def test_nine_is_a_mode(monkeypatch):
    monkeypatch.setenv("HADATHNA_CORPUS", "nine")

    assert corpus.mode() == "nine" == corpus.NINE


@pytest.mark.parametrize("raw", ["Nine", "nine-books", "bukhari,nine", "ten", "0"])
def test_an_unknown_corpus_stops_the_server_at_startup(monkeypatch, raw):
    """A misspelling must fail, not pick a corpus: clients cache the tool list."""
    monkeypatch.setenv("HADATHNA_CORPUS", raw)

    with pytest.raises(ValueError, match="HADATHNA_CORPUS"):
        corpus.mode()
    with pytest.raises(ValueError, match="bukhari or nine"):
        create_server()


def test_the_command_exits_before_it_serves_with_a_clear_message():
    env = {**os.environ, "HADATHNA_CORPUS": "nine-books"}
    run = subprocess.run(
        [sys.executable, "-m", "hadathna_mcp.server", "--http"],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )

    assert run.returncode != 0
    assert "HADATHNA_CORPUS" in run.stderr
    assert "bukhari or nine" in run.stderr


async def test_the_environment_picks_the_mode_of_the_server(monkeypatch):
    """create_server() with no mode argument serves whatever HADATHNA_CORPUS says."""
    monkeypatch.setenv("HADATHNA_CORPUS", "nine")
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(probe_answers), base_url="http://api.test"
    )

    async with Client(create_server(http)) as client:
        tools = (await client.list_tools()).tools

    assert sorted(tool.name for tool in tools) == [
        "get_hadith",
        "get_judgments",
        "get_narrator",
        "get_narrator_biography",
        "get_narrator_criticism",
        "get_parallels",
        "search_hadiths",
        "search_narrators",
        "verify_quote",
    ], "nine mode publishes its own nine tools"


# --- nine mode: nine tools, one probe, the build_id in the log --------------


async def test_nine_mode_registers_its_nine_tools_and_its_instructions(connect):
    async with connect(probe_answers, mode="nine") as client:
        tools = (await client.list_tools()).tools
        instructions = client.instructions

    assert sorted(tool.name for tool in tools) == [
        "get_hadith",
        "get_judgments",
        "get_narrator",
        "get_narrator_biography",
        "get_narrator_criticism",
        "get_parallels",
        "search_hadiths",
        "search_narrators",
        "verify_quote",
    ]
    assert instructions is not None, "T12 publishes the nine-mode instructions"
    assert instructions.startswith("Tools over the nine books")


async def test_nine_mode_probes_api_v4_once_and_logs_the_build(connect, requests, caplog):
    with caplog.at_level(logging.INFO, logger="hadathna_mcp"):
        async with connect(probe_answers, mode="nine") as client:
            await client.list_tools()

    assert [request.url.path for request in requests] == [PROBE], (
        "one probe, and nothing else: nine mode reads no /api/v3"
    )
    said = " ".join(record.getMessage() for record in caplog.records)
    assert f"build_id={BUILD_ID}" in said


# --- /health ----------------------------------------------------------------


def test_bukhari_mode_health_names_the_corpus_and_probes_nothing():
    response, sent = health("bukhari")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": package_version(),
        "corpus": "bukhari",
    }
    assert sent == [], "bukhari mode reads a stable /api/v3 and has nothing to probe"


def test_nine_mode_health_names_the_corpus_and_the_probe_passed():
    response, sent = health("nine")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": package_version(),
        "corpus": "nine",
    }
    assert [request.url.path for request in sent] == [PROBE]


@pytest.mark.parametrize(
    "handler",
    [
        pytest.param(unreachable, id="unreachable"),
        pytest.param(server_error, id="503"),
        pytest.param(not_found, id="404"),
        pytest.param(not_json, id="not-json"),
    ],
)
def test_nine_mode_health_fails_when_the_probe_fails(handler):
    """The probe failing stops /health, not the process: no crash, no v3 fallback."""
    client, sent = serve("nine", handler)
    with client:
        first = client.get("/health")
        second = client.get("/health")

    assert first.status_code != 200
    assert first.json() == {
        "status": "unavailable",
        "version": package_version(),
        "corpus": "nine",
    }
    assert second.status_code != 200
    assert [request.url.path for request in sent] == [PROBE], (
        "the probe runs once at startup, not on every health check"
    )


# --- PostHog ----------------------------------------------------------------


def test_the_corpus_is_a_posthog_property():
    """Every auto-captured event carries the corpus, next to its other properties."""
    options = server.analytics_options("nine")

    assert options.event_properties is not None
    assert options.event_properties({}, None) == {"corpus": "nine"}
