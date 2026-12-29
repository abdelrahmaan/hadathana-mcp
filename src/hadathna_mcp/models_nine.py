"""The nine-mode replies: /api/v4's JSON, in the fields a model must act on.

A nine-mode model is its own class, never the al-Bukhari one: the two corpora name
different things (a nine-book hadith is a `uid` in a `collection`, and a narrator is
the string `n:<id>`), and the al-Bukhari shapes carry `page_url`. Nothing here holds
a URL of any kind: the nine books have no reader page yet (spec 013 §Non-goals), so a
reply cites a hadith by its `uid` and by the `citation` the data prints.

`reconstructed` marks a rebuilt text: it is never the printed book's words (spec 012
rule 2), so the flag travels at the unit, at each section, and on a search row. A
placeholder chain position carries the data's `label` and no id, because it is not a
narrator.

Every field is one `/api/v4` sends (`app/models/v4.py` on the backend), and a field
the API adds later is dropped rather than refused (`extra="ignore"`): a new API field
never breaks a call, and a URL it might add never reaches the model.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

# The nine books, by the id /api/v4 speaks: the build's own citation names (spec 012
# rule 10; `app/services/jami.py` BOOK_NAMES on the backend). The ids are frozen
# (spec 013 rule 2), /api/v4/collections answers the same table, and the startup probe
# reads it; the nine-mode tests hold this copy to that reply's names.
COLLECTIONS: dict[int, str] = {
    1: "صحيح البخاري",
    2: "صحيح مسلم",
    3: "سنن أبي داود",
    4: "جامع الترمذي",
    5: "سنن النسائي",
    6: "سنن ابن ماجه",
    7: "الموطأ",
    8: "مسند أحمد",
    9: "مسند الدارمي",
}

# A search result's matn is cut where the al-Bukhari search already cuts it; the
# al-Bukhari model's limit was measured at 705 of 7,076 entries longer than 800.
SEARCH_MATN_LIMIT = 800
ELLIPSIS = "…"


class V4Model(BaseModel):
    """A model built from the /api/v4 JSON: fields it does not know are dropped."""

    model_config = ConfigDict(extra="ignore")


def book_name(collection: int) -> str:
    """The book an id names, or «collection <id>» when the nine-book table lacks it."""
    return COLLECTIONS.get(collection) or f"collection {collection}"


# --- one hadith -------------------------------------------------------------


class Number(V4Model):
    """One printed number of a hadith: the data's own citation line, verbatim.

    `number` is None on a row the edition prints without a figure; `scheme` and
    `edition` name the numbering the line belongs to (Malik's restarts in every
    kitab), and `kitab`/`bab` are where the number is printed.
    """

    number: int | None = Field(
        default=None,
        description="The printed number; null on a row the edition prints without one.",
    )
    scheme: str = ""
    edition: str = ""
    citation: str = Field(
        description=(
            "The reference in the data's own words, with its edition and number. Cite "
            "it word for word, with the unit's uid."
        )
    )
    kitab: str = ""
    bab: str = ""
    corrected: bool = False
    suspect: bool = False


class Section(V4Model):
    """One section of a unit in print order: its text and whose words they are."""

    section: str
    text: str = ""
    voice: str | None = None
    kind: str | None = None
    label: str | None = None
    reconstructed: bool = Field(
        default=False,
        description="True on a rebuilt text: never quote it as the book's own words.",
    )
    seq: int | None = None


class Link(V4Model):
    """One position of a chain: a named narrator, or a placeholder with its label.

    `id` is `n:<id>`, and a placeholder position has none (it is not a narrator) and
    carries the data's `label` instead. `form` is the transmission word before this
    position in the printed chain; the first link has none.
    """

    id: str | None = None
    name: str = ""
    label: str | None = None
    form: str | None = None


class Route(V4Model):
    """One hadith's use of one chain, compiler → source, as the data holds it.

    `uid` is the route's own id (`r:<main_id>.<isnad_id>`): pass it to get_hadith to
    read the hadith it is in. `addition`/`adder` say a later transmitter added the
    route, and `last_not_compiler` that its compiler end is not the book's compiler.
    """

    uid: str
    type: str | None = None
    links: list[Link] = Field(default_factory=list)
    addition: bool = False
    adder: str | None = None
    last_not_compiler: bool = False
    servable: bool = False
    audit: str = ""
    repeated_narrator: bool = False


class UnitSummary(V4Model):
    """One hadith as a search lists it: its uid, its book, its matn and its citations.

    `matn_truncated` is this server's, not the API's: a matn longer than
    SEARCH_MATN_LIMIT characters is cut and the flag says so, and get_hadith with the
    same uid has the whole text.
    """

    uid: str = Field(description="This unit's id on the nine books. Pass it to get_hadith.")
    collection: int = 0
    collection_name: str = ""
    kind: str | None = None
    matn: str = ""
    matn_truncated: bool = Field(
        default=False,
        description="True when matn is cut at 800 characters; get_hadith has it whole.",
    )
    numbers: list[Number] = Field(default_factory=list)
    kitab: str = ""
    bab: str = ""
    has_matn: bool = False
    reconstructed: bool = Field(
        default=False,
        description="True when a rebuilt text is among its sections: not the book's words.",
    )

    @model_validator(mode="after")
    def _cut_matn(self) -> "UnitSummary":
        if len(self.matn) > SEARCH_MATN_LIMIT:
            self.matn = self.matn[:SEARCH_MATN_LIMIT] + ELLIPSIS
            self.matn_truncated = True
        return self


class Unit(V4Model):
    """One hadith unit whole: its printed text, its numbers and its chains.

    `sections` and `paragraph_sections` are every section in print order, each with
    its own voice and reconstruction flag; `routes` and `paragraph_routes` are the
    chains, each link named, a placeholder labelled and never given an id.
    """

    uid: str
    collection: int = 0
    collection_name: str = ""
    kind: str | None = None
    matn: str = ""
    sanad: str = ""
    after_matn: str = ""
    narration: str = ""
    sections: list[Section] = Field(default_factory=list)
    paragraph_sections: list[Section] = Field(default_factory=list)
    numbers: list[Number] = Field(default_factory=list)
    routes: list[Route] = Field(default_factory=list)
    paragraph_routes: list[Route] = Field(default_factory=list)
    has_matn: bool = False
    reconstructed: bool = False


class HadithSearchResult(V4Model):
    """One page of a phrase search, in the API's own order: collection, paragraph, unit."""

    total: int = Field(description="How many units match, across all pages.")
    offset: int = Field(description="How many units this page skipped.")
    next_offset: int | None = Field(
        default=None,
        description="Pass as offset for the next page; null on the last page.",
    )
    results: list[UnitSummary] = Field(default_factory=list)


class HadithUnits(V4Model):
    """The units one request names: by uid, or every unit a book's number holds.

    `collection`, `collection_name` and `number` are set only for a number read.
    `kitabs` is non-empty when a Malik number falls in several kitabs: no units then,
    and the kitabs to choose from. `note` says what to do next, and is empty when
    units is the answer.
    """

    units: list[Unit] = Field(default_factory=list)
    collection: int | None = None
    collection_name: str = ""
    number: int | None = None
    kitabs: list[str] = Field(default_factory=list)
    note: str = ""


# --- a quoted text ----------------------------------------------------------


class QuoteMatch(V4Model):
    """One place the quoted words occur: the unit, its book, and the data's citations.

    The route sends `citations`, one line per printed number; a reply that names a
    single `citation` instead is read as a one-line list, so a field still settling on
    the route cannot empty a match's reference.
    """

    uid: str
    collection: int = 0
    collection_name: str = ""
    citations: list[str] = Field(
        default_factory=list,
        description="The data's citation line(s) for the unit: cite them word for word.",
    )
    section: str = Field(
        default="", description="The section the words are in, such as matn or sanad."
    )

    @model_validator(mode="before")
    @classmethod
    def _read_citation(cls, data: Any) -> Any:
        """Read a single `citation` as a one-item `citations` list."""
        if not isinstance(data, dict) or "citations" in data or "citation" not in data:
            return data
        citation = data["citation"]
        return {**data, "citations": citation if isinstance(citation, list) else [citation]}


class QuoteCheck(V4Model):
    """Whether the words occur, and what was searched when they do not.

    `found` is this server's, read off `matches`. `scope` is the API's own record of
    what the search covered — the collections, and the id or number when one was
    given — and `note` reads it in words, so a negative names its scope.
    """

    found: bool = Field(description="True when the words occur letter for letter.")
    matches: list[QuoteMatch] = Field(default_factory=list)
    total: int = 0
    scope: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "What the API searched: `collections` (the books), and the `uid` or "
            "`number` when one was given."
        ),
    )
    build_id: str = Field(
        default="", description="The Gold build that answered; an eval run is pinned to it."
    )
    note: str = Field(
        default="", description="What was searched, and what a negative means."
    )


# --- a narrator -------------------------------------------------------------


class NarratorSummary(V4Model):
    """One narrator as a name search pages him: the fields that tell namesakes apart."""

    uid: str = Field(description="The narrator's id, n:<id>; pass it to the narrator tools.")
    name: str = ""
    short_name: str = ""
    kunya: str = ""
    nisba: str = ""
    laqab: str = ""
    famous_name: str = ""
    tabaqa: str = ""
    death_year: str = ""
    birth_year: str = ""
    is_companion: bool = False
    companion_title: str | None = None
    routes: int = 0
    hadiths: int = 0
    biography_entries: int = 0


class NarratorSearchResult(V4Model):
    """One page of a narrator name search, best match first."""

    total: int = Field(description="How many narrators match, across all pages.")
    offset: int = Field(description="How many narrators this page skipped.")
    next_offset: int | None = Field(
        default=None,
        description="Pass as offset for the next page; null on the last page.",
    )
    results: list[NarratorSummary] = Field(default_factory=list)


class Relation(V4Model):
    """One teacher or student, with what the graph shares between him and the narrator."""

    uid: str = Field(description="The other narrator's id, n:<id>; pass it to get_narrator.")
    name: str = ""
    hadiths: int = 0
    routes: int = 0
    forms: dict[str, int] = Field(default_factory=dict)


class Places(V4Model):
    """The five place columns the data holds for a narrator."""

    birth_city: str = ""
    death_city: str = ""
    living_city: str = ""
    journey_city: str = ""
    journey_date: str = ""


class Grade(V4Model):
    """One rank the data records for a narrator, and the statement that holds it."""

    term: str = ""
    text: str = ""
    say_id: int | None = None
    is_taqreeb: bool = False


class BiographyBook(V4Model):
    """One tarjama book that holds the narrator: its `book_id` is the biography's source."""

    book_id: int = Field(description="Pass to get_narrator_biography as source.")
    title: str = ""
    entries: int = 0


class BookRoutes(V4Model):
    """A narrator's routes and hadiths in one of the nine books."""

    collection: int = 0
    collection_name: str = ""
    routes: int = 0
    hadiths: int = 0


class Narrator(NarratorSummary):
    """One narrator's profile, with his teachers and students, most routes first.

    `teacher_count` and `student_count` are this server's: the counts the graph holds,
    before the tool's `limit` cut the lists, so a short list is never "he taught
    nobody".
    """

    martaba_ibn_hajar: str = ""
    martaba_zahabi: str = ""
    places: Places = Field(default_factory=Places)
    grades: list[Grade] = Field(default_factory=list)
    biography_by_book: list[BiographyBook] = Field(default_factory=list)
    routes_by_book: list[BookRoutes] = Field(default_factory=list)
    teachers: list[Relation] = Field(default_factory=list)
    students: list[Relation] = Field(default_factory=list)
    teacher_count: int = Field(
        default=0, description="All teachers the graph holds; teachers lists the first limit."
    )
    student_count: int = Field(
        default=0, description="All students the graph holds; students lists the first limit."
    )


class BiographyEntry(V4Model):
    """One biography entry (`b:`): its book, its place in it, and the text whole."""

    uid: str
    narrator_uid: str
    book_id: int
    book_title: str = ""
    part: int | None = None
    page: int | None = None
    page_rule: str = ""
    text: str = ""
    shared_with: list[str] = Field(default_factory=list)


class Biography(V4Model):
    """One page of a narrator's biography entries, one tarjama book at a time."""

    total: int = Field(description="How many entries the data holds, across all pages.")
    offset: int = Field(description="How many entries this page skipped.")
    next_offset: int | None = Field(
        default=None,
        description="Pass as offset for the next page; null on the last page.",
    )
    entries: list[BiographyEntry] = Field(default_factory=list)


# --- what the critics said (014 M1, over /api/v4) ---------------------------


class Speaker(V4Model):
    """The critic a saying is by; no `id` when the data gives him none."""

    id: str | None = None
    name: str = ""


class RecordedIn(V4Model):
    """A book that records a saying's words, and where; a missing figure is None."""

    title: str
    part: int | None = None
    page: int | None = None


class OnNarration(V4Model):
    """The other narration a saying names: its first unit and the data's citation."""

    uid: str | None = None
    collection: int = 0
    collection_name: str = ""
    citation: str = ""


class Saying(V4Model):
    """One classical judgment, whole.

    `verbatim` false means `text` is the encyclopedia's summary of the words, or
    words its page does not hold, and is never to be shown as the critic's own.
    `on` says which narration it is on: `this` one, `other` (the one
    `on_narration` names), only `attached` to this one or to another
    (`attached_other`), or `unspecified`; `attached_total` counts the hadiths it
    is attached to.
    """

    uid: str
    speaker: Speaker = Field(default_factory=Speaker)
    text: str = ""
    verbatim: bool = False
    kind: str = "classical"
    recorded_in: RecordedIn | None = None
    on: str = ""
    on_narration: OnNarration | None = None
    attached_total: int = 0


class DorarSummary(V4Model):
    """One dorar.net summary line: its report of `muhaddith`'s ruling in `source`.

    `compiler_label` true means `hukm` is instead dorar's own label for a hadith in
    the compiler's book, never the compiler's grade. `print_as` is the line to show,
    with the attribution the data allows.
    """

    uid: str
    kind: str = "dorar"
    hukm: str = ""
    muhaddith: str = ""
    source: str = ""
    print_as: str = ""
    rawi: str = ""
    compiler_label: bool = False


class Judgments(V4Model):
    """A hadith's judgments: its own sayings, the other narrations', and dorar's.

    `sayings` and `dorar` are always whole; `other_sayings` is a page of
    `other_total`, and `next_offset` is where the next one starts.
    """

    uid: str
    sayings: list[Saying] = Field(default_factory=list)
    other_sayings: list[Saying] = Field(default_factory=list)
    other_total: int = 0
    next_offset: int | None = Field(
        default=None,
        description="Pass as offset for more other_sayings; null on the last page.",
    )
    dorar: list[DorarSummary] = Field(default_factory=list)
    build_id: str = ""
    note: str = ""


# --- the takhrij groups and the madar (014 M1, over /api/v4) ----------------


class BookCounts(V4Model):
    """One book's share of a takhrij group: its units and its servable routes."""

    collection: int
    collection_name: str = ""
    narrations: int = 0
    routes: int = 0


class GroupLabel(V4Model):
    """One matn-comparison label, and how many pairs of the group carry it."""

    phrase: str
    pairs: int = 0


class ParallelMember(V4Model):
    """One unit of a takhrij group, with its first printed number's citation line.

    `reference` is the «مثله»/«نحوه» word the book prints instead of a matn, and
    `reconstructed` marks a rebuilt text.
    """

    uid: str
    collection: int
    collection_name: str = ""
    citation: str = ""
    kind: str | None = None
    has_matn: bool = False
    reference: str | None = None
    reconstructed: bool = False


class MadarCompanion(V4Model):
    """The routes that start from one Companion, and where they meet, if anywhere."""

    id: str
    name: str = ""
    routes: int = 0
    case: str = ""
    madar_id: str | None = None


class MadarMeeting(V4Model):
    """A madar: the routes through him, his students, and whose routes meet at him."""

    id: str
    name: str = ""
    routes: int = 0
    students: int = 0
    companion_ids: list[str] = Field(default_factory=list)


class Madar(V4Model):
    """The graph's madar of one group: a measure over its routes, never a ruling."""

    case: str
    routes: int = 0
    unnamed_routes: int = 0
    companions: list[MadarCompanion] = Field(default_factory=list)
    meetings: list[MadarMeeting] = Field(default_factory=list)


class ParallelGroup(V4Model):
    """One takhrij group, whole; `madar` is null only when `madar_reason` says why.

    The group's own uid (a tg:) is not one this server's tools take back, so it is
    dropped here. `member_count` is the whole group's, whatever page of its
    members the reply holds.
    """

    collections: list[BookCounts] = Field(default_factory=list)
    labels: list[GroupLabel] = Field(default_factory=list)
    members: list[ParallelMember] = Field(default_factory=list)
    member_count: int = 0
    madar: Madar | None = None
    madar_reason: str | None = None


class Parallels(V4Model):
    """Every takhrij group a hadith sits in, one page of their members at a time.

    The members are paged across the groups, 20 a page: `total` counts them all,
    and `next_offset` is the next member to ask for, null on the last page.
    """

    uid: str
    groups: list[ParallelGroup] = Field(default_factory=list)
    build_id: str = ""
    total: int = Field(
        default=0, description="All members across the groups, on every page."
    )
    offset: int = Field(
        default=0, description="How many members this page skipped, across the groups."
    )
    next_offset: int | None = Field(
        default=None,
        description="Pass as offset for the next page; null on the last page.",
    )
    note: str = ""


# --- what the critics said about a narrator (014 M1, over /api/v4) ----------


class CriticismItem(V4Model):
    """One statement on a narrator, whole.

    `speakers` holds the named scholars only, every one of them: a saying two
    scholars share is never one's. An item with no speakers is a modern editor's
    or a reporter's words, or unattributed: `kind` says which, `via` names the editor
    or the reporter when the data does, and an unattributed one names nobody —
    and `verbatim` false means the source page does not hold these words as they are.
    """

    uid: str
    speakers: list[Speaker] = Field(default_factory=list)
    via: str | None = None
    text: str = ""
    verbatim: bool = False
    kind: str = ""
    source: RecordedIn | None = None


class NarratorCriticism(V4Model):
    """One page of what the critics said about a narrator, as the API pages it."""

    total: int = Field(description="How many items the data holds, across all pages.")
    offset: int = Field(description="How many items this page skipped.")
    next_offset: int | None = Field(
        default=None,
        description="Pass as offset for the next page; null on the last page.",
    )
    items: list[CriticismItem] = Field(default_factory=list)
    note: str = ""
