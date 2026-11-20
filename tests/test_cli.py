"""How `hadathna-mcp` is served: stdio by default, Streamable HTTP on --http (Phase 5)."""

import pytest

from hadathna_mcp.server import run_options


def test_with_no_flag_it_serves_stdio():
    assert run_options([]) == ("stdio", {})


def test_http_listens_on_localhost_only():
    transport, options = run_options(["--http"])

    assert transport == "streamable-http"
    assert options == {"host": "127.0.0.1", "port": 8765}


def test_the_port_can_be_chosen():
    assert run_options(["--http", "--port", "9100"])[1]["port"] == 9100


def test_a_port_without_http_is_refused():
    with pytest.raises(SystemExit):
        run_options(["--port", "9100"])
