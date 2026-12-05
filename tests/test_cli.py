"""How `hadathana-mcp` is served: stdio by default, Streamable HTTP on --http."""

import pytest

from hadathna_mcp.server import run_options


@pytest.fixture(autouse=True)
def no_http_settings(monkeypatch):
    """Every test starts from the defaults, whatever the developer's shell holds."""
    for name in (
        "HADATHNA_HTTP_HOST",
        "HADATHNA_HTTP_PORT",
        "HADATHNA_ALLOWED_HOSTS",
        "MCP_SESSION_PER_MINUTE",
        "MCP_SESSION_PER_DAY",
        "MCP_LIMITS_ENABLED",
        "MCP_LIMITS_EXEMPT_CIDRS",
    ):
        monkeypatch.delenv(name, raising=False)


def test_with_no_flag_it_serves_stdio():
    assert run_options([]) == ("stdio", {})


def test_http_listens_on_localhost_only():
    transport, options = run_options(["--http"])

    assert transport == "streamable-http"
    assert options == {
        "host": "127.0.0.1",
        "port": 8765,
        "stateless_http": True,
        "json_response": True,
        "transport_security": None,
    }


def test_the_container_address_and_allowed_hosts_come_from_the_environment(
    monkeypatch,
):
    monkeypatch.setenv("HADATHNA_HTTP_HOST", "0.0.0.0")
    monkeypatch.setenv("HADATHNA_HTTP_PORT", "9000")
    monkeypatch.setenv("HADATHNA_ALLOWED_HOSTS", "mcp.hadathana.app")

    transport, options = run_options(["--http"])

    assert transport == "streamable-http"
    assert options["host"] == "0.0.0.0"
    assert options["port"] == 9000
    assert options["transport_security"].allowed_hosts == [
        "mcp.hadathana.app",
        "mcp.hadathana.app:*",
    ]


def test_the_port_can_be_chosen():
    assert run_options(["--http", "--port", "9100"])[1]["port"] == 9100


def test_a_port_on_the_command_line_wins_over_the_environment(monkeypatch):
    monkeypatch.setenv("HADATHNA_HTTP_PORT", "9000")

    assert run_options(["--http", "--port", "9100"])[1]["port"] == 9100


def test_an_unusable_port_setting_is_a_usage_error(monkeypatch):
    monkeypatch.setenv("HADATHNA_HTTP_PORT", "eighty")

    with pytest.raises(SystemExit):
        run_options(["--http"])


def test_an_unusable_limit_setting_is_a_usage_error(monkeypatch):
    monkeypatch.setenv("MCP_SESSION_PER_DAY", "many")

    with pytest.raises(SystemExit):
        run_options(["--http"])


def test_an_unusable_exempt_list_is_a_usage_error(monkeypatch):
    monkeypatch.setenv("MCP_LIMITS_EXEMPT_CIDRS", "not-a-cidr")

    with pytest.raises(SystemExit):
        run_options(["--http"])


def test_a_port_without_http_is_refused():
    with pytest.raises(SystemExit):
        run_options(["--port", "9100"])
