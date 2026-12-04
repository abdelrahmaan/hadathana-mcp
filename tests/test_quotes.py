"""The letter-for-letter comparison verify_quote makes, and the citation in words.

No network: every case is a literal string.
"""

from hadathna_mcp.models import hadith_citation
from hadathna_mcp.quotes import context, continues, find, fold
from hadathna_mcp.server import search_phrases

MATN = "«إِنَّما الأعمالُ بِالنِّيَّاتِ، وإِنَّما لِكُلِّ امْرِئٍ ما نَوَىَ»."


# --- fold ------------------------------------------------------------------


def test_fold_drops_marks_and_folds_the_letters_the_api_folds():
    assert fold("إِنَّمَا الأَعْمَالُ بِالنِّيَّةِ")[0] == "انما الاعمال بالنيه"
    assert fold("حـدثنا مُؤْمِنٌ قارِئٌ فَتىً ٱلرَّحْمٰنِ")[0] == "حدثنا مومن قاري فتي الرحمن"


def test_fold_turns_each_run_of_punctuation_and_space_into_one_space():
    assert fold("  «قال: نعم»،  _وهو_ ؟ ")[0] == "قال نعم وهو"


def test_fold_maps_each_character_back_to_the_text():
    text = "«قالَ: نعم»"
    folded, positions = fold(text)
    assert folded == "قال نعم"
    assert [text[index] for index in positions] == ["ق", "ا", "ل", ":", "ن", "ع", "م"]


# --- find ------------------------------------------------------------------


def test_find_returns_the_span_as_the_text_writes_it():
    start, end = find(fold("انما الاعمال بالنيات وانما")[0], MATN)
    assert MATN[start:end] == "إِنَّما الأعمالُ بِالنِّيَّاتِ، وإِنَّما"


def test_find_keeps_the_last_letters_marks():
    start, end = find("نوي", MATN)
    assert MATN[start:end] == "نَوَىَ"


def test_find_matches_whole_words_only():
    assert find("نيات", MATN) is None, "inside «بالنيات»"
    assert find("الاعمال بالني", MATN) is None, "a word cut short"
    assert find("", MATN) is None


def test_find_misses_a_different_word():
    assert find(fold("انما الاعمال بالنيه")[0], MATN) is None


# --- continues and context ---------------------------------------------------


def test_continues_is_false_where_the_saying_or_sentence_ends():
    _, end = find("نوي", MATN)
    assert continues(MATN, end) is False
    assert continues("قال نعم. ثم", len("قال نعم")) is False
    assert continues("قال نعم", len("قال نعم")) is False


def test_continues_is_true_where_more_of_the_sentence_follows():
    _, end = find("بالنيات", MATN)
    assert continues(MATN, end) is True, "a comma does not end the sentence"


def test_context_marks_where_it_cut():
    text = "ا" * 100 + "ب" + "ج" * 100
    before, after = context(text, 100, 101)
    assert before == "…" + "ا" * 80
    assert after == "ج" * 80 + "…"
    assert context("ابج", 1, 2) == ("ا", "ج")


# --- search_phrases ----------------------------------------------------------


def test_search_phrases_try_the_whole_quote_then_its_longest_pieces():
    assert search_phrases("في النوم فكان لا يري") == [
        "في النوم فكان لا يري",
        "النوم فكان",
        "النوم",
    ]
    assert search_phrases("الدين النصيحه") == ["الدين النصيحه", "النصيحه"]
    assert search_phrases("حدثنا") == ["حدثنا"]


def test_search_phrases_keep_the_whole_quote_within_the_apis_200_characters():
    quote = " ".join(["كلمه"] * 60)
    whole = search_phrases(quote)[0]
    assert len(whole) <= 200
    assert quote.startswith(whole) and not whole.endswith(" ")


# --- citation ------------------------------------------------------------------


def test_a_citation_names_the_book_the_chapter_and_the_number():
    assert hadith_citation("كتاب الصوم", "باب وجوب صوم رمضان", [1891]) == (
        "صحيح البخاري، كتاب الصوم، باب وجوب صوم رمضان، رقم (1891)"
    )


def test_a_citation_lists_every_number_of_the_entry():
    assert hadith_citation("كتاب الوضوء", "باب", [3, 4]).endswith("رقم (3، 4)")


def test_a_citation_leaves_out_an_empty_chapter_and_the_editors_brackets():
    assert hadith_citation("[ كتاب الجنائز]", "", [1302]) == (
        "صحيح البخاري، كتاب الجنائز، رقم (1302)"
    )
    assert hadith_citation("[أبواب التهجد]", "  ", [1131]) == (
        "صحيح البخاري، أبواب التهجد، رقم (1131)"
    )
