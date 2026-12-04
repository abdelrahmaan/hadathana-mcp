"""Where page_url points: the public site, unless HADATHNA_SITE_URL says otherwise."""

from hadathna_mcp.links import DEFAULT_SITE_URL, hadith_page_url, narrator_page_url


def test_with_no_setting_it_points_at_the_public_site(monkeypatch):
    monkeypatch.delenv("HADATHNA_SITE_URL", raising=False)

    assert DEFAULT_SITE_URL == "https://www.hadathana.app"
    assert hadith_page_url(1) == "https://www.hadathana.app/hadith/1"
    assert narrator_page_url(1398) == "https://www.hadathana.app/narrator?nid=1398"


def test_the_setting_wins_without_a_trailing_slash(monkeypatch):
    monkeypatch.setenv("HADATHNA_SITE_URL", "http://localhost:3000/")

    assert hadith_page_url(221) == "http://localhost:3000/hadith/221"
    assert narrator_page_url(55) == "http://localhost:3000/narrator?nid=55"
