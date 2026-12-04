"""The recorded v3 fixtures still carry every field the MCP models read.

The models ignore unknown fields (`extra="ignore"`), so a field renamed in v3
would come back as its default and no tool test would fail. This walks every
model over its fixture: the top level, then the first item of each list.
"""

import json
from pathlib import Path
from typing import Any, get_args, get_origin

import pytest
from pydantic import BaseModel

from hadathna_mcp.models import (
    Biography,
    HadithNumberEntries,
    HadithSearchResult,
    Narrator,
    NarratorSearchResult,
    TopicList,
)

FIXTURES = Path(__file__).parent / "fixtures"

# (fixture, the model the tool builds from it, fields the tool renames, fields
# the tool fills in itself rather than reading them from the API).
CASES = [
    (
        "v3_hadiths_search.json",
        HadithSearchResult,
        {"results": "items"},
        {"offset", "next_offset", "page_url", "citation", "matn_truncated"},
    ),
    ("v3_hadith_4.json", HadithNumberEntries, {}, {"page_url", "summary", "citation"}),
    ("v3_hadith_221.json", HadithNumberEntries, {}, {"page_url", "summary", "citation"}),
    (
        "v3_narrators_search.json",
        NarratorSearchResult,
        {"results": "items"},
        {"offset", "next_offset", "page_url"},
    ),
    ("v3_narrator.json", Narrator, {}, {"page_url"}),
    (
        "v3_biography.json",
        Biography,
        {},
        {"page_url", "omitted_sources", "offset", "next_offset", "length", "truncated"},
    ),
    ("v3_topics.json", TopicList, {}, set()),
]


def list_model(annotation: Any) -> type[BaseModel] | None:
    """The model inside `list[Model]`, or None for any other annotation."""
    if get_origin(annotation) is not list:
        return None
    (item,) = get_args(annotation)
    return item if isinstance(item, type) and issubclass(item, BaseModel) else None


def missing_fields(
    model: type[BaseModel],
    data: dict[str, Any],
    renames: dict[str, str],
    derived: set[str],
    path: str = "",
) -> list[str]:
    """Every field `model` declares that `data` does not hold."""
    missing = []
    for name, field in model.model_fields.items():
        if name in derived:
            continue
        key = renames.get(name, name)
        if key not in data:
            missing.append(f"{path}{name} (fixture key {key!r})")
            continue
        item_model = list_model(field.annotation)
        if item_model is None:
            continue
        items = data[key]
        if items:
            missing += missing_fields(
                item_model, items[0], {}, derived, f"{path}{name}[0]."
            )
    return missing


@pytest.mark.parametrize(
    ("fixture", "model", "renames", "derived"),
    CASES,
    ids=[f"{fixture}:{model.__name__}" for fixture, model, _, _ in CASES],
)
def test_every_model_field_is_in_its_recorded_fixture(fixture, model, renames, derived):
    data = json.loads((FIXTURES / fixture).read_text(encoding="utf-8"))
    missing = missing_fields(model, data, renames, derived)
    assert missing == [], (
        f"{fixture} no longer holds fields {model.__name__} reads: {missing}"
    )
