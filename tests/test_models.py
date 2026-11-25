"""The shapes the server derives: a chain's summary, and a biography within a budget.

No network: every case is a hand written v3 response.
"""

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from hadathna_mcp.models import Chain, ChainLink
from hadathna_mcp.server import (
    BIOGRAPHY_SOURCE_LIMIT,
    BIOGRAPHY_TOTAL_BUDGET,
    shape_biography,
)


def chain(*links: tuple[str, str | None], chain_id: str = "chain_1") -> Chain:
    return Chain.model_validate(
        {
            "chain_id": chain_id,
            "type": "primary",
            "links": [
                {"narrator_id": index, "name": name, "transmission": transmission}
                for index, (name, transmission) in enumerate(links, start=1)
            ],
        }
    )


# --- chain summary ---------------------------------------------------------


def test_a_link_is_followed_by_the_word_that_leads_to_the_next_link():
    summary = chain(
        ("الحميدي عبد الله بن الزبير", "حدثنا"),
        ("سفيان", "حدثنا"),
        ("عمرو بن دينار", "عن"),
    ).summary

    assert summary == "الحميدي عبد الله بن الزبير حدثنا سفيان عن عمرو بن دينار"


def test_a_link_without_a_form_is_joined_with_anana():
    summary = chain(
        ("علقمة بن وقاص", None),
        ("عمر بن الخطاب", None),
    ).summary

    assert summary == "علقمة بن وقاص عن عمر بن الخطاب"
    assert "البخاري" not in summary, "no name the data does not hold"
    assert "النبي" not in summary, "no name the data does not hold"


def test_a_chain_of_one_link_is_just_that_name():
    assert chain(("أبو هريرة", "حدثنا")).summary == "أبو هريرة"


def test_a_link_keeps_the_name_the_chain_wrote():
    summary = chain(
        ("عَبْدانُ", "حـدثنا"),
        ("عَبْدُ اللهِ", "أخبَرَنا"),
    ).summary

    assert summary == "عَبْدانُ أخبَرَنا عَبْدُ اللهِ"


def test_the_summary_is_only_the_chain_links():
    links = [ChainLink.model_validate({"narrator_id": 1, "name": "أ"})]
    assert Chain(chain_id="c", type="primary", links=links).summary == "أ"


# --- biography budget ------------------------------------------------------


def biography(*lengths: int) -> dict:
    """A v3 biography with one source per length, each holding a known end."""
    return {
        "narrator_id": 7,
        "url": "https://www.bukhari-pedia.net/rwah/7",
        "sources": [
            {"source": f"كتاب {index}", "text": f"ا{index}" + "ب" * (length - 2)}
            for index, length in enumerate(lengths, start=1)
        ],
    }


def test_a_short_source_is_returned_whole():
    shaped = shape_biography(biography(50, 120))

    assert [source.text for source in shaped.sources] == [
        "ا1" + "ب" * 48,
        "ا2" + "ب" * 118,
    ]
    assert [source.length for source in shaped.sources] == [50, 120]
    assert [source.truncated for source in shaped.sources] == [False, False]
    assert shaped.omitted_sources == []


def test_a_long_source_is_cut_keeping_its_end():
    text = "ا" * 4_999 + "خ"
    shaped = shape_biography(
        {
            "narrator_id": 7,
            "url": "https://www.bukhari-pedia.net/rwah/7",
            "sources": [{"source": "تهذيب الكمال", "text": text}],
        }
    )

    (source,) = shaped.sources
    assert source.length == 5_000
    assert source.truncated is True
    assert len(source.text) == BIOGRAPHY_SOURCE_LIMIT
    assert source.text.startswith("…")
    assert source.text.endswith("خ"), "the verdict at the end is what survives"
    assert source.text == "…" + text[-(BIOGRAPHY_SOURCE_LIMIT - 1) :]


def test_the_sources_together_stay_within_the_total_budget():
    shaped = shape_biography(biography(*([2_000] * 12)))

    assert sum(len(source.text) for source in shaped.sources) <= BIOGRAPHY_TOTAL_BUDGET
    assert len(shaped.sources) == 8, "a 1,200 character source no longer fits"
    assert shaped.omitted_sources == [
        "كتاب 9",
        "كتاب 10",
        "كتاب 11",
        "كتاب 12",
    ]


def test_a_short_source_is_not_cut_to_fill_the_budget():
    """A source under the limit is whole or named as omitted, never cut short."""
    shaped = shape_biography(biography(*([2_000] * 8), 950, 147))

    assert len(shaped.sources) == 8
    assert all(len(source.text) == BIOGRAPHY_SOURCE_LIMIT for source in shaped.sources)
    assert shaped.omitted_sources == ["كتاب 9", "كتاب 10"]


def test_a_short_source_is_returned_whole_by_name():
    shaped = shape_biography(biography(120), source="كتاب 1")

    assert shaped.sources[0].text == "ا1" + "ب" * 118
    assert shaped.sources[0].truncated is False
    assert shaped.next_offset is None


def test_a_source_is_paged_by_characters_from_its_start():
    text = ("أبجد" * 800)[:3_000]
    data = {
        "narrator_id": 7,
        "url": "https://www.bukhari-pedia.net/rwah/7",
        "sources": [{"source": "تهذيب الكمال", "text": text}],
    }

    first = shape_biography(data, source="تهذيب الكمال")
    assert first.sources[0].text == text[:BIOGRAPHY_SOURCE_LIMIT]
    assert first.offset == 0
    assert first.next_offset == BIOGRAPHY_SOURCE_LIMIT
    assert first.sources[0].length == 3_000
    assert first.sources[0].truncated is True

    second = shape_biography(data, source="تهذيب الكمال", offset=first.next_offset)
    assert second.sources[0].text == text[1_200:2_400]
    assert second.next_offset == 2_400

    last = shape_biography(data, source="تهذيب الكمال", offset=second.next_offset)
    assert last.sources[0].text == text[2_400:]
    assert last.sources[0].length == 3_000
    assert last.next_offset is None


def test_a_source_name_that_is_not_there_names_the_ones_that_are():
    with pytest.raises(ToolError, match="No source named"):
        shape_biography(biography(10, 20), source="كتاب مفقود")


def test_an_offset_past_the_end_is_refused():
    with pytest.raises(ToolError, match="past the end"):
        shape_biography(biography(100), source="كتاب 1", offset=100)
