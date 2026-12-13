"""Every call names the server's version and the tool, so the API can count usage.

The corpus follows a space after the version: the API reads the version with
`^hadathna-mcp/(\\S+)` (app/mcp_usage.py), so it stays the first token whatever the
mode appends.
"""

import re
from importlib.metadata import version

import pytest

from hadathna_mcp.api import user_agent

pytestmark = pytest.mark.anyio

CALLS = [
    ("search_hadiths", {"query": "الصيام"}),
    ("get_hadith", {"number": 1}),
    ("search_narrators", {"name": "الحميدي"}),
    ("get_narrator", {"narrator_id": 729}),
    ("get_narrator_biography", {"narrator_id": 729}),
    ("list_topics", {}),
]

# The backend's own reading of the header, copied from app/mcp_usage.py.
BACKEND_VERSION = re.compile(r"^hadathna-mcp/(\S+)")


@pytest.mark.parametrize(("tool", "arguments"), CALLS)
async def test_each_call_carries_the_version_and_the_tool(connect, requests, tool, arguments):
    async with connect() as client:
        await client.call_tool(tool, arguments)

    assert requests, f"{tool} sent no request"
    for request in requests:
        assert request.headers["user-agent"] == (
            f"hadathna-mcp/{version('hadathana-mcp')} corpus=bukhari"
        )
        assert request.headers["x-mcp-tool"] == tool


@pytest.mark.parametrize("corpus", ["bukhari", "nine"])
def test_the_corpus_follows_a_space_and_the_version_stays_the_first_token(corpus):
    agent = user_agent(corpus)

    assert agent == f"hadathna-mcp/{version('hadathana-mcp')} corpus={corpus}"
    match = BACKEND_VERSION.match(agent)
    assert match is not None, agent
    assert match.group(1) == version("hadathana-mcp"), (
        "the backend counts the version, so it may not carry the corpus"
    )
