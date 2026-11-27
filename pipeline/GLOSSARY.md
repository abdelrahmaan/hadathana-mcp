# Shamela hadith data

Turns the pages of a printed hadith book on shamela.ws into records a person can check.

## Layers

**Bronze**:
A page or narrator profile exactly as the site sent it.
_Avoid_: Raw scrape, dump

**Silver**:
A page as printed: its text, and where each link, page mark and footnote sits in it.
_Avoid_: Cleaned data

**Gold**:
Everything decided by a rule or a person on top of silver.
_Avoid_: Processed data

## The book

**Page**:
One shamela.ws page, named by its page id; storage, not a unit of meaning.
_Avoid_: Hadith page

**Printed page**:
The page of the paper edition, marked inside the text as ⦗N⦘.

**Kitab**:
The top division of the book that a page belongs to.
_Avoid_: Chapter

**Marker**:
The printed number that opens a piece of text, such as `299 -`, `16 - (15)`, or in Sahih Muslim `(3008)` alone on its line.
_Avoid_: Hadith id

**Number**:
The hadith number a marker prints (Muhammad Fu'ad Abd al-Baqi's). A label: it can repeat and one report can carry several.
_Avoid_: Id, key

**Local number**:
In Sahih Muslim, the count of an entry inside its kitab (the 16 in `16 - (15)`).
_Avoid_: Hadith number, sub-number

**Sub-index**:
The meem index after a number (`م 1`), marking text attached to that number.

## Text units

**Segment**:
A literal run of text, cut only at a marker, a heading or a new chain.
_Avoid_: Block, record

**Relation**:
An inference that two segments belong together, with the rule that proposed it and its review status.
_Avoid_: Merge

**Report**:
The segments joined by accepted relations: one narration, with its numbers, text and narrators. The product.
_Avoid_: Hadith row, hadith unit

**Entry**:
In Sahih Muslim, what shares one `local (number)` mark inside a kitab: one or more routes of a hadith.

**Isnad**:
The chain of narrators.
_Avoid_: Sanad text

**Matn**:
The reported words or event, after the chain.

**Tahwil**:
The mark `(ح)`, where another chain starts inside the same segment.

## Narrators

**Narrator link**:
The site's identification of a name in the text, by its narrator id. Not part of the printed book.

**Rawi id**:
The narrator id a record vouches for; null when the name has no usable link.
_Avoid_: Narrator number

**Placeholder id**:
Ids 0, 1 and 2, which stand for "a woman", "and others" and the like, never one person.

**Id status**:
How far a rawi id can be trusted: `page_link`, `unlinked`, `flagged` or `corrected`.

**Zone**:
Whether a name stands in the isnad (value `sanad`, as the existing records spell it), in the matn, or cannot be told.

**Override**:
A decision a person made, with its evidence, that changes what the rules produced.
_Avoid_: Patch, fix
