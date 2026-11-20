"""Where the server finds the API: the public one, unless HADATHNA_API_URL says otherwise."""

from hadathna_mcp.api import api_url


def test_with_no_setting_it_reads_the_public_api(monkeypatch):
    monkeypatch.delenv("HADATHNA_API_URL", raising=False)

    assert api_url() == "https://api.hadathana.app"


def test_the_setting_wins_without_a_trailing_slash(monkeypatch):
    monkeypatch.setenv("HADATHNA_API_URL", "http://localhost:8001/")

    assert api_url() == "http://localhost:8001"
