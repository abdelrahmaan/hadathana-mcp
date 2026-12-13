"""The bukhari mode is 0.2.2 exactly: its tools and instructions may not drift (spec 013, T10).

The snapshot was written from this code as it stood at 0.2.2, before the mode switch
existed. A failure here means the al-Bukhari mode changed: a new tool, a reworded
description, a moved schema bound, or a reworded instruction. That is allowed, but only
as a deliberate change that updates the snapshot in the same commit (and a version that
says so).
"""

import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.anyio

SNAPSHOT = Path(__file__).parent / "snapshots" / "tools_bukhari_0.2.2.json"
INSTRUCTIONS_SNAPSHOT = (
    Path(__file__).parent / "snapshots" / "instructions_bukhari_0.2.2.txt"
)


def published(tools) -> list[dict]:
    """What a client caches: each tool's name, description and input schema, by name."""
    return [
        {
            "name": tool.name,
            "description": tool.description,
            "input_schema": tool.input_schema,
        }
        for tool in sorted(tools, key=lambda tool: tool.name)
    ]


async def test_bukhari_mode_publishes_the_0_2_2_tools_unchanged(connect):
    async with connect() as client:
        tools = (await client.list_tools()).tools

    assert published(tools) == json.loads(SNAPSHOT.read_text(encoding="utf-8"))


async def test_bukhari_mode_publishes_the_0_2_2_instructions_unchanged(connect):
    async with connect() as client:
        instructions = client.instructions

    assert instructions == INSTRUCTIONS_SNAPSHOT.read_text(encoding="utf-8")
