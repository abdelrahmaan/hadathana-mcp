"""What each tool returns: the v3 API's JSON, in the fields a model must act on.

A model may leave a v3 field out; it never renames one, so every field here carries a
name the API sends. Terms follow GLOSSARY.md.
"""

from pydantic import BaseModel, ConfigDict, Field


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


class Chain(V3Model):
    chain_id: str
    type: str = Field(description="primary, nested or follow_up.")
    links: list[ChainLink] = Field(
        description="In order, from al-Bukhari's teacher back to the source."
    )


class EntrySummary(V3Model):
    """One entry found by a search: its matn in full, without its chains."""

    url: str = Field(description="The entry's page on bukhari-pedia.net, to cite.")
    hadith_numbers: list[int] = Field(
        description="The hadith numbers this entry holds. Pass any of them to get_hadith."
    )
    book: str
    chapter: str
    title: str = ""
    topics: list[str] = Field(
        default_factory=list, description="Pass one to search_hadiths(topic=...)."
    )
    matn: str = Field(description="The matn in full.")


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

    url: str = Field(description="The entry's page on bukhari-pedia.net, to cite.")
    hadith_numbers: list[int] = Field(
        description="The hadith numbers this entry holds."
    )
    book: str
    chapter: str
    title: str = ""
    topics: list[str] = Field(default_factory=list)
    text: str = Field(
        description="The fully voweled original text, as the source wrote it."
    )
    sanad: str
    matn: str
    tawabi: str | None = None
    chains: list[Chain]


class HadithNumberEntries(V3Model):
    """Every entry that holds one hadith number: two, for 221, 4952 and 5472."""

    hadith_number: int
    entries: list[Entry]


# --- narrators -------------------------------------------------------------


class NarratorSummary(V3Model):
    narrator_id: int = Field(description="Pass to get_narrator or search_hadiths.")
    full_name: str | None = None
    name_in_chain: str = Field(description="How chains usually name this narrator.")
    rank: str | None = Field(
        default=None, description="The narrator's grade, such as صحابي or ثقة."
    )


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
    name: str
    shared_hadiths: int = Field(
        description="Distinct hadiths in which the two are next to each other in a chain."
    )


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
    text: str


class Biography(V3Model):
    narrator_id: int
    url: str = Field(description="The narrator's page on bukhari-pedia.net, to cite.")
    sources: list[BiographySource] = Field(
        description="What each book of tarajim says about the narrator, in full."
    )


# --- topics ----------------------------------------------------------------


class TopicCount(V3Model):
    topic: str = Field(description="Exact topic name for search_hadiths(topic=...).")
    entries: int = Field(description="How many entries carry this topic.")


class TopicList(V3Model):
    items: list[TopicCount] = Field(description="Most used first.")
