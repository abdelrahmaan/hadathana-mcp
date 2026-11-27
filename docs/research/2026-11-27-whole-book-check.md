# Whole-book run of Sahih Muslim (book 711)

Measured on 2026-11-27 from the saved pages (all 9,037), offline.

## What the first run showed

18 hadith numbers between 1 and 3033 were in no report. Two printed forms were not read:
`(3008)` alone at the start of a line, and two numbers joined by a slash (`(1697/ 1698)`,
`106/ 107 - (730)`). The text under them was glued to the report before. Both forms are read now.

## After the fix

| What | Count |
|---|---|
| Segments / relations / reports | 9,032 / 23 / 7,635 |
| Distinct numbers, 1 to 3033 | 3,030 |
| Narrator mentions | 46,817 |
| In the isnad / matn / zone unknown | 36,064 / 1,240 / 9,513 |
| Mentions on a placeholder id (`rawi_id` null) | 62 |
| Check problems | 55 |

Numbers 2633, 2822 and 2874 were not found in the text or footnotes of any saved page.
No line that opens like a number mark is left unread, except the chapter title on page 79.

## The 55 check problems

None is a difference between a saved page and its record. They wait for the exception list
(milestone 4).

- 8: the site's special-number field disagrees with the printed number, on pages 625, 626, 981,
  1995, 5257, 5258, 8811 and 8812.
- 6: a number is printed ahead of the one expected (pages 4195, 6100, 8015, 8534, 8643, 8797).
- 41: the entry number inside a kitab is repeated, out of order, skipped, or restarts where the
  site's breadcrumb does not name a new kitab.

## For a person to decide

Likely misprints; nothing was changed. A correction goes in `overrides.jsonl` with evidence.

- Page 218 prints entry number 497 between 103 and 105.
- Page 3792 prints entry number 631 between 360 and 362.
- Pages 4195 and 4196 print hadith number 1736 right after two entries numbered 1436.
