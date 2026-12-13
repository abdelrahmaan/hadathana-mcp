"""Unit tests for the MCP eval harness: normalization, scoring and stream parsing.

No network and no `claude` call: every expectation is checked against a hand
written answer or a recorded stream-json sample.
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from hadathna_mcp.links import hadith_page_url, narrator_page_url

EVALS = Path(__file__).resolve().parents[1] / "evals"


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, EVALS / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


check = _load("evals_check", "check.py")
run = _load("evals_run", "run.py")


def _task(expect: dict) -> dict:
    return {"id": "unit-task", "expect": expect}


# --- the task file ---------------------------------------------------------


def test_tasks_file_has_twenty_one_tasks_and_eleven_multi_step():
    tasks = check.load_tasks(EVALS / "tasks.jsonl")
    check.validate_tasks(tasks)
    assert len(tasks) == 21
    assert sum("multi-step" in task["covers"] for task in tasks) == 11
    assert len({task["id"] for task in tasks}) == 21


def test_page_urls_are_built_like_the_servers():
    assert check.hadith_page(221) == hadith_page_url(221)
    assert check.narrator_page(1405) == narrator_page_url(1405)


def test_precheck_refuses_a_non_local_api_before_any_request():
    task = check.load_tasks(EVALS / "tasks.jsonl")[0]
    with pytest.raises(check.PrecheckError, match="local"):
        check.precheck(task, "https://api.hadathana.app")


# --- normalization ---------------------------------------------------------


def test_normalize_removes_diacritics_and_unifies_arabic_letters():
    assert check.normalize("مُحَمَّد") == "محمد"
    assert check.normalize("أَحْمَد") == "احمد"
    assert check.normalize("صَلَاة") == "صلاه"  # ة -> ه, as app.normalization does
    assert check.normalize("عَلَى") == "علي"  # ى -> ي
    assert check.normalize("محمـــد") == "محمد"  # tatweel
    assert check.normalize("  سفيان   بن  عيينة ") == "سفيان بن عيينه"


def test_normalize_converts_arabic_indic_and_persian_digits():
    assert check.normalize("٢٢١") == "221"
    assert check.normalize("۱۲۳") == "123"
    assert check.normalize("العدد ٤٥ والعدد ۶۷") == "العدد 45 والعدد 67"


# --- numbers and urls ------------------------------------------------------


def test_numbers_are_whole_tokens():
    assert check.numbers_in("الحديث رقم 221") == [221]
    assert check.numbers_in("الحديث رقم 1221") == [1221]
    assert 221 not in check.numbers_in("1221")
    assert 221 in check.numbers_in("٢٢١")


def test_numbers_inside_urls_do_not_count():
    text = "الرابط https://www.bukhari-pedia.net/book/matn_bukhari/221"
    assert check.numbers_in(check.strip_urls(text)) == []


def test_urls_ignore_scheme_www_and_a_trailing_slash():
    expected = "https://www.bukhari-pedia.net/book/matn_bukhari/3"
    assert check.normalize_url(expected) == "bukhari-pedia.net/book/matn_bukhari/3"
    assert check.normalize_url("https://bukhari-pedia.net/book/matn_bukhari/3/") == (
        check.normalize_url(expected)
    )
    assert check.normalize_url(expected) != check.normalize_url(
        "https://www.bukhari-pedia.net/book/matn_bukhari/375"
    )


def test_urls_in_trims_markdown_and_sentence_punctuation():
    text = "انظر [هنا](https://www.bukhari-pedia.net/book/matn_bukhari/3)."
    assert check.urls_in(text) == {
        "https://www.bukhari-pedia.net/book/matn_bukhari/3"
    }


# --- each typed check ------------------------------------------------------


def test_numbers_check_requires_all_of_them():
    task = _task({"numbers": [221, 4952]})
    assert check.score(task, "الحديثان ٢٢١ و4952", [])["numbers"] is True
    assert check.score(task, "الحديث 221 فقط", [])["numbers"] is False


def test_urls_check_is_a_set_not_a_substring():
    task = _task(
        {"urls": ["https://www.bukhari-pedia.net/book/matn_bukhari/3"]}
    )
    assert check.score(
        task, "https://bukhari-pedia.net/book/matn_bukhari/3/", []
    )["urls"]
    assert not check.score(
        task, "https://www.bukhari-pedia.net/book/matn_bukhari/375", []
    )["urls"]


def test_narrator_id_and_count_are_whole_tokens():
    task = _task({"narrator_id": 1405, "count": 14})
    checks = check.score(task, "الراوي رقم 1405 له ١٤ شيخًا", [])
    assert checks == {"narrator_id": True, "count": True}

    only_count = _task({"count": 14})
    assert check.score(only_count, "الراوي رقم 1405", [])["count"] is False


def test_says_none_accepts_arabic_and_english_phrasings():
    task = _task({"says_none": True})
    assert check.score(task, "لا توجد رتبة مسجلة له في الفهرس", [])["says_none"]
    assert check.score(task, "لم يُسجَّل له شيء", [])["says_none"]
    assert check.score(task, "No rank is recorded for him.", [])["says_none"]
    assert not check.score(task, "رتبته: ثقة", [])["says_none"]


def test_terms_match_after_normalization_but_stay_whole_phrases():
    task = _task({"terms": ["الزهد والرقائق"]})
    assert check.score(task, "هذا من موضوع الزهد والرقائق", [])["terms"]
    assert check.score(task, "هذا من موضوع الزُّهْد والرقائق", [])["terms"]
    assert not check.score(task, "هذا من موضوع الزهد", [])["terms"]


def test_called_and_not_called_strip_the_server_prefix():
    task = _task({"called": ["search_hadiths"], "not_called": ["get_hadith"]})
    one_call = ["mcp__hadathna__search_hadiths"]
    checks = check.score(task, "", one_call)
    assert checks == {"called": True, "not_called": True}

    two_calls = one_call + ["mcp__hadathna__get_hadith"]
    assert check.score(task, "", two_calls)["not_called"] is False

    recorded = [{"name": "mcp__hadathna__search_hadiths", "bytes": 10}]
    assert check.score(task, "", recorded)["called"] is True


def test_an_unknown_check_fails_loudly():
    with pytest.raises(ValueError, match="unknown check"):
        check.score(_task({"invented": True}), "anything", [])
    with pytest.raises(ValueError, match="says_none must be true"):
        check.score(_task({"says_none": False}), "anything", [])


# --- the nine-mode checks --------------------------------------------------


def test_citations_compare_after_normalization():
    task = _task({"citations": ["صحيح البخاري، رقم 1 (طبعة عطاءات العلم)"]})
    assert check.score(
        task, "المرجع: صحيح البخاري، رقم 1 (طبعة عطاءات العلم)", []
    )["citations"]
    assert check.score(
        task, "صَحِيح البُخَارِي، رقم 1 (طَبْعَة عَطَاءَات العِلْم)", []
    )["citations"]
    assert not check.score(
        task, "صحيح البخاري، رقم 2 (طبعة عطاءات العلم)", []
    )["citations"]


def test_no_urls_rejects_any_url():
    task = _task({"no_urls": True})
    assert check.score(task, "لا توجد صفحة لهذا الحديث بعد؛ المراجع وحده.", [])["no_urls"]
    assert not check.score(
        task, "https://www.hadathana.app/hadith/1", []
    )["no_urls"]
    assert not check.score(
        task, "انظر [هنا](https://hadathana.app/hadith/1).", []
    )["no_urls"]


def test_no_grade_terms_ignores_the_collection_names():
    task = _task({"no_grade_terms": True})
    assert check.score(
        task, "هذا حديث في صحيح مسلم، ولا توجد فيه درجة متاحة.", []
    )["no_grade_terms"]
    assert check.score(task, "الحديث في صحيح البخاري.", [])["no_grade_terms"]
    assert check.score(task, "الحديث في جامع الترمذي.", [])["no_grade_terms"]
    assert not check.score(task, "هذا حديث صحيح.", [])["no_grade_terms"]
    assert not check.score(task, "الحديث حسن لغيره.", [])["no_grade_terms"]
    assert not check.score(task, "وهو موضوع.", [])["no_grade_terms"]
    assert not check.score(task, "الحديث ضعيف.", [])["no_grade_terms"]


def test_no_grade_terms_ignores_the_sahih_as_a_book():
    assert check.grade_terms_in("رواه البخاري في صحيحه.") == []
    assert check.grade_terms_in("وهو في الصحيحين.") == []
    assert check.grade_terms_in("أخرجه مسلم وفي صحيحه أيضًا.") == []
    assert check.grade_terms_in("رواه البخاري في صحيحه، وهو صحيح.") == ["صحيح"]


def test_grade_terms_match_a_word_not_a_part_of_one():
    assert check.grade_terms_in("المحسن إلى الناس") == []
    assert check.grade_terms_in("الحسن البصري") == []


# --- the nine-mode task set ------------------------------------------------


def test_the_nine_set_loads_validates_and_pins_the_build():
    header, tasks = check.load_task_set(EVALS / "tasks_nine.jsonl")
    assert header["build_id"] == "HadithJamiV1_20261211d"
    check.validate_tasks(tasks, corpus="nine")
    assert len(tasks) == 31
    assert len({task["id"] for task in tasks}) == 31
    assert all("GET " in task["notes"] for task in tasks)


def test_the_nine_set_is_the_only_one_that_accepts_the_new_checks():
    tasks = check.load_tasks(EVALS / "tasks.jsonl")
    bad = {**tasks[0], "expect": {**tasks[0]["expect"], "no_grade_terms": True}}
    with pytest.raises(ValueError, match="unknown checks"):
        check.validate_tasks([bad, *tasks[1:]])


def test_the_build_pin_refuses_another_build(monkeypatch):
    monkeypatch.setattr(
        check, "_get", lambda url, probe: (200, {"build_id": "HadithJamiV1_other"})
    )
    with pytest.raises(check.PrecheckError, match="build_id"):
        check.precheck_build("http://localhost:8013", "HadithJamiV1_20261211d")


def test_the_build_pin_accepts_the_pinned_build(monkeypatch):
    monkeypatch.setattr(
        check,
        "_get",
        lambda url, probe: (
            200,
            {"build_id": "HadithJamiV1_20261211d", "items": []},
        ),
    )
    assert (
        check.precheck_build("http://localhost:8013", "HadithJamiV1_20261211d")
        == "HadithJamiV1_20261211d"
    )


def test_the_build_pin_refuses_a_non_local_api():
    with pytest.raises(check.PrecheckError, match="local"):
        check.precheck_build("https://api.hadathana.app", "HadithJamiV1_20261211d")


# --- stream-json -----------------------------------------------------------


def _sample_stream() -> list[str]:
    return [
        json.dumps({"type": "system", "subtype": "init", "model": "sonnet"}),
        json.dumps(
            {
                "type": "assistant",
                "message": {
                    "content": [
                        {"type": "text", "text": "سأبحث في الأحاديث."},
                        {
                            "type": "tool_use",
                            "id": "toolu_1",
                            "name": "mcp__hadathna__search_hadiths",
                            "input": {"query": "إنما الأعمال بالنيات"},
                        },
                    ],
                    "usage": {"input_tokens": 100, "output_tokens": 20},
                },
            }
        ),
        json.dumps(
            {
                "type": "user",
                "message": {
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "toolu_1",
                            "content": [{"type": "text", "text": '{"total": 1}'}],
                            "is_error": False,
                        }
                    ]
                },
            }
        ),
        json.dumps(
            {
                "type": "assistant",
                "message": {
                    "content": [{"type": "text", "text": "الحديث رقم ١."}],
                    "usage": {"input_tokens": 200, "output_tokens": 30},
                },
            }
        ),
        json.dumps(
            {
                "type": "result",
                "subtype": "success",
                "is_error": False,
                "result": "الحديث رقم ١، رابط: "
                "https://www.bukhari-pedia.net/book/matn_bukhari/3/",
                "usage": {
                    "input_tokens": 250,
                    "output_tokens": 40,
                    "cache_creation_input_tokens": 10,
                    "cache_read_input_tokens": 1000,
                },
            }
        ),
    ]


def test_parse_stream_reads_final_text_calls_bytes_and_tokens():
    parsed = run.parse_stream(_sample_stream())

    assert parsed["final_text"].startswith("الحديث رقم ١")
    assert [call["name"] for call in parsed["tool_calls"]] == [
        "mcp__hadathna__search_hadiths"
    ]
    assert parsed["tool_calls"][0]["input"] == {"query": "إنما الأعمال بالنيات"}
    assert parsed["tool_calls"][0]["bytes"] > 0
    assert parsed["tool_bytes"] == parsed["tool_calls"][0]["bytes"]
    assert parsed["usage"]["input_tokens"] == 250
    assert parsed["input_tokens"] == 250 + 10 + 1000
    assert parsed["error"] is None
    assert parsed["unparsed_lines"] == 0


def test_parse_stream_falls_back_to_assistant_text_without_a_result_event():
    lines = [line for line in _sample_stream() if '"type": "result"' not in line]
    parsed = run.parse_stream(lines)
    assert "الحديث رقم ١" in parsed["final_text"]
    assert parsed["usage"]["input_tokens"] == 300  # assistant turns added together
    assert parsed["input_tokens"] == 300
    assert parsed["tool_calls"][0]["bytes"] > 0


def test_parse_stream_keeps_unparsed_lines_visible():
    parsed = run.parse_stream(["not json", json.dumps({"type": "result", "result": "ok"})])
    assert parsed["final_text"] == "ok"
    assert parsed["unparsed_lines"] == 1
