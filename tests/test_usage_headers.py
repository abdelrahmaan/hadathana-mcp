"""Every call names the server's version and the tool, so the API can count usage."""

from importlib.metadata import version

import pytest

pytestmark = pytest.mark.anyio

CALLS = [
    ("search_hadiths", {"query": "الصيام"}),
    ("get_hadith", {"number": 1}),
    ("search_narrators", {"name": "الحميدي"}),
    ("get_narrator", {"narrator_id": 729}),
    ("get_narrator_biography", {"narrator_id": 729}),
    ("list_topics", {}),
]


@pytest.mark.parametrize(("tool", "arguments"), CALLS)
async def test_each_call_carries_the_version_and_the_tool(connect, requests, tool, arguments):
    async with connect() as client:
        await client.call_tool(tool, arguments)

    assert requests, f"{tool} sent no request"
    for request in requests:
        assert request.headers["user-agent"] == f"hadathna-mcp/{version('hadathana-mcp')}"
        assert request.headers["x-mcp-tool"] == tool
