"""What each tool returns: the v3 API's JSON, in the fields a model must act on.

A model may leave a v3 field out (every model leaves out the source page's `url`,
so only Hadathana's `page_url` reaches the model); it never renames one, so every field here carries a
name the API sends. Fields the server derives from a response are marked as such in
their description. Terms follow GLOSSARY.md.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .links import hadith_page_url, narrator_page_url


class V3Model(BaseModel):
    """A model built from the v3 JSON: extra fields are dropped, the rest keep their names."""

    model_config = ConfigDict(extra="ignore")


# --- hadiths ---------------------------------------------------------------


class ChainLink(V3Model):
    narrator_id: int | None = Field(
        description="Pass to get_narrator. None when the narrator is not identified."
    )
    name: str = Field(description="The name as this chain writes it.")
    display_name: str | None = Field(
        default=None, description="The name the narrator index gives this narrator."
    )
    transmission: str | None = Field(
        default=None, description="The word of transmission, such as حدثنا or عن."
    )
    transmission_type: str | None = Field(
        default=None,
        description="How the link was transmitted, such as samaa or anana.",
    )
    is_explicit_hearing: bool | None = Field(
        default=None,
        description="True when the wording says the narrator heard it directly.",
    )

    @field_validator("transmission")
    @classmethod
    def _without_tatweel(cls, word: str | None) -> str | None:
        """«حـدثنا» as «حدثنا»: the source stretches some words with a tatweel."""
        return word.replace("\u0640", "") if word else word


def chain_summary(links: list[ChainLink]) -> str:
    """The chain in words: each name, then the word that leads to the next link.

    The word of transmission sits before the name it belongs to in the sanad, so a
    link is followed by the next link's transmission word, or «عن» when that link
    has none. The last link closes the summary, with no word after it.
    """
    if not links:
        return ""
    parts: list[str] = []
    for link, following in zip(links, links[1:]):
        parts += [link.name, (following.transmission or "").strip() or "عن"]
    parts.append(links[-1].name)
    return " ".join(parts)


class Chain(V3Model):
    chain_id: str
    type: str = Field(description="primary, nested or follow_up.")
    links: list[ChainLink] = Field(
        description="In order, from al-Bukhari's teacher back to the source."
    )
    summary: str = Field(
        default="",
        description=(
            "The chain in words, from al-Bukhari's teacher to the last link: each "
            "narrator, then the transmission word that leads to the next link."
        ),
    )

    @model_validator(mode="after")
    def _fill_summary(self) -> "Chain":
        if not self.summary:
            self.summary = chain_summary(self.links)
        return self


# A search result's matn is cut here: 705 of the 7,076 entries are longer (dev API,
# 2026-12-05; median 245 characters, p95 1,069, longest 13,459). get_hadith keeps it whole.
SEARCH_MATN_LIMIT = 800
ELLIPSIS = "…"

CITATION_DESCRIPTION = (
    "A ready reference in words: «صحيح البخاري، <book>، <chapter>، رقم (<numbers>)», "
    "built only from this entry's own book, chapter (left out when empty) and hadith "
    "numbers, in Western digits like hadith_numbers, several numbers as «رقم (3، 4)». "
    "Cite it with page_url."
)


def hadith_citation(book: str, chapter: str, numbers: list[int]) -> str:
    """«صحيح البخاري، كتاب الصوم، باب وجوب صوم رمضان، رقم (1891)».

    Only what the entry holds: no edition, volume or page. The editors' brackets
    around some book names («[ كتاب الجنائز]») are dropped. Every number is listed,
    not a range: all 7,076 entries hold consecutive numbers, 9 at most, and each is
    a hadith a reader can look up on its own.
    """
    parts = ["صحيح البخاري"]
    for name in (book.strip().strip("[]"), chapter):
        name = " ".join(name.split())
        if name:
            parts.append(name)
    if numbers:
        parts.append(f"رقم ({'، '.join(str(number) for number in numbers)})")
    return "، ".join(parts)


class EntrySummary(V3Model):
    """One entry found by a search, without its chains; a long matn is cut."""

    page_url: str = Field(
        default="",
        description="The entry's page on Hadathana, the reader's page to cite.",
    )
    hadith_numbers: list[int] = Field(
        description="The hadith numbers this entry holds. Pass any of them to get_hadith."
    )
    book: str
    chapter: str
    title: str = ""
    topics: list[str] = Field(
        default_factory=list, description="Pass one to search_hadiths(topic=...)."
    )
    matn: str = Field(
        description=(
            f"The matn; when matn_truncated is true, only its first {SEARCH_MATN_LIMIT} "
            "characters and «…»: call get_hadith for the whole text."
        )
    )
    matn_truncated: bool = Field(
        default=False,
        description=(
            f"True when matn is cut at {SEARCH_MATN_LIMIT} characters; get_hadith has "
            "the whole matn."
        ),
    )
    citation: str = Field(default="", description=CITATION_DESCRIPTION)

    @model_validator(mode="after")
    def _fill_derived(self) -> "EntrySummary":
        if not self.page_url and self.hadith_numbers:
            self.page_url = hadith_page_url(self.hadith_numbers[0])
        if not self.citation:
            self.citation = hadith_citation(self.book, self.chapter, self.hadith_numbers)
        if len(self.matn) > SEARCH_MATN_LIMIT:
            self.matn = self.matn[:SEARCH_MATN_LIMIT] + ELLIPSIS
            self.matn_truncated = True
        return self


class MeaningSearchResult(V3Model):
    mode: str = Field(
        description=(
            "meaning: ranked by meaning (any language); bm25: by words only (meaning "
            "search is off or over its monthly limit), so an Arabic query matters most."
        )
    )
    note: str | None = Field(default=None, description="Why the mode is bm25, when it says.")
    results: list[EntrySummary] = Field(description="Entries, best match first.")


class HadithSearchResult(V3Model):
    total: int = Field(description="How many entries match, across all pages.")
    offset: int = Field(description="How many entries this page skipped.")
    next_offset: int | None = Field(
        default=None,
        description="Pass as offset for the next page; null on the last page.",
    )
    results: list[EntrySummary]


class Entry(V3Model):
    """A whole entry: one hadith, or several consecutive ones shown together."""

    page_url: str = Field(
        default="",
        description="The entry's page on Hadathana, the reader's page to cite.",
    )
    hadith_numbers: list[int] = Field(
        description="The hadith numbers this entry holds."
    )
    book: str
    chapter: str
    title: str = ""
    topics: list[str] = Field(default_factory=list)
    sanad: str
    matn: str
    tawabi: str | None = None
    chains: list[Chain]
    citation: str = Field(default="", description=CITATION_DESCRIPTION)

    @model_validator(mode="after")
    def _fill_derived(self) -> "Entry":
        if not self.page_url and self.hadith_numbers:
            self.page_url = hadith_page_url(self.hadith_numbers[0])
        if not self.citation:
            self.citation = hadith_citation(self.book, self.chapter, self.hadith_numbers)
        return self


class HadithNumberEntries(V3Model):
    """Every entry that holds one hadith number: two, for 221, 4952 and 5472."""

    hadith_number: int
    entries: list[Entry]


# --- quotes ----------------------------------------------------------------


class QuoteMatch(BaseModel):
    """One place a quote occurs: built by the server, not read from the API."""

    hadith_numbers: list[int] = Field(description="The numbers of the entry it is in.")
    where: Literal["matn", "sanad"]
    text: str = Field(
        description="The matched words exactly as the entry writes them, with diacritics."
    )
    before: str = Field(
        description="Up to 80 characters before the match; … where more text precedes."
    )
    after: str = Field(
        description="Up to 80 characters after the match; … where more text follows."
    )
    continues: bool = Field(
        description=(
            "True when the sentence goes on after the quote (no full stop, ?, ! or "
            "closing » follows it): the quote is not the whole sentence."
        )
    )
    page_url: str = Field(description="The entry's page on Hadathana, to cite.")
    citation: str = Field(description=CITATION_DESCRIPTION)


class QuoteCheck(BaseModel):
    found: bool = Field(
        description=(
            "True when the quote occurs letter for letter in a sanad or matn checked."
        )
    )
    matches: list[QuoteMatch] = Field(description="Where it occurs; at most 3.")
    checked_hadiths: list[int] = Field(
        description="The hadith numbers whose entries were read in full and compared."
    )
    note: str = Field(description="What the result means and what to do next.")


# --- narrators -------------------------------------------------------------


class NarratorSummary(V3Model):
    narrator_id: int = Field(description="Pass to get_narrator or search_hadiths.")
    page_url: str = Field(
        default="",
        description="The narrator's page on Hadathana, the reader's page to cite.",
    )
    full_name: str | None = None
    name_in_chain: str = Field(description="How chains usually name this narrator.")
    rank: str | None = Field(
        default=None, description="The narrator's grade, such as صحابي or ثقة."
    )

    @model_validator(mode="after")
    def _fill_page_url(self) -> "NarratorSummary":
        if not self.page_url:
            self.page_url = narrator_page_url(self.narrator_id)
        return self


class NarratorSearchResult(V3Model):
    total: int = Field(description="How many narrators match, across all pages.")
    offset: int = Field(description="How many narrators this page skipped.")
    next_offset: int | None = Field(
        default=None,
        description="Pass as offset for the next page; null on the last page.",
    )
    results: list[NarratorSummary]


class RelatedNarrator(V3Model):
    narrator_id: int = Field(description="Pass to get_narrator.")
    page_url: str = Field(
        default="",
        description="The narrator's page on Hadathana, the reader's page to cite.",
    )
    name: str
    shared_hadiths: int = Field(
        description="Distinct hadiths in which the two are next to each other in a chain."
    )

    @model_validator(mode="after")
    def _fill_page_url(self) -> "RelatedNarrator":
        if not self.page_url:
            self.page_url = narrator_page_url(self.narrator_id)
        return self


class Narrator(NarratorSummary):
    kunya: str | None = None
    era: str | None = None
    location: str | None = None
    scholarly_opinion: str | None = Field(
        default=None, description="What the scholars said of this narrator, summarised."
    )
    hadith_count: int = Field(description="Hadiths this narrator appears in.")
    teacher_count: int = Field(description="All teachers; `teachers` lists the strongest `limit`.")
    student_count: int = Field(description="All students; `students` lists the strongest `limit`.")
    teachers: list[RelatedNarrator] = Field(
        description="Who passed hadiths to this narrator, most shared hadiths first."
    )
    students: list[RelatedNarrator] = Field(
        description="Who received hadiths from this narrator, most shared hadiths first."
    )


class BiographySource(V3Model):
    source: str = Field(description="The classical book the text comes from.")
    text: str = Field(
        description=(
            "The text; its end when the source is longer than the per-source limit, "
            "with … where its start was cut."
        )
    )
    length: int = Field(
        default=0, description="The full text's characters, before any cut."
    )
    truncated: bool = Field(
        default=False, description="True when text is not the whole source."
    )

    @model_validator(mode="after")
    def _fill_length(self) -> "BiographySource":
        if not self.length:
            self.length = len(self.text)
        return self


class Biography(V3Model):
    narrator_id: int
    page_url: str = Field(
        default="",
        description="The narrator's page on Hadathana, the reader's page to cite.",
    )
    sources: list[BiographySource] = Field(
        description=(
            "What each book of tarajim says, in order; each text is the end of its "
            "source, at most the per-source limit."
        )
    )
    omitted_sources: list[str] = Field(
        default_factory=list,
        description="Sources the total budget left out; read one with source=.",
    )
    offset: int = Field(
        default=0,
        description="With `source`: characters into it that this page starts at; 0 otherwise.",
    )
    next_offset: int | None = Field(
        default=None,
        description=(
            "With `source`: pass as offset for the next page; null when the source "
            "ends or no source was chosen."
        ),
    )

    @model_validator(mode="after")
    def _fill_page_url(self) -> "Biography":
        if not self.page_url:
            self.page_url = narrator_page_url(self.narrator_id)
        return self


# --- topics ----------------------------------------------------------------


class TopicCount(V3Model):
    topic: str = Field(description="Exact topic name for search_hadiths(topic=...).")
    entries: int = Field(description="How many entries carry this topic.")


class TopicList(V3Model):
    items: list[TopicCount] = Field(description="Most used first.")
