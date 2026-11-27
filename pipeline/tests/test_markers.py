from __future__ import annotations

import unittest

from markers import find_markers, strip_marks

CASES = [
    ("٢٩٩ - حَدَّثَنَا", [((299,), None)]),
    ("٤٠٨ - ٤٠٩ - حَدَّثَنَا", [((408, 409), None)]),
    ("٦٢ (م ١) - حَدَّثَنَا", [((62,), 1)]),
    ("١٣٩٠ م (٣) - حَدَّثَنَا", [((1390,), 3)]),
    ("٩٩ (م) - وَقَالَ", [((99,), 0)]),
    ("مُحَمَّدُ\n⦗٢٣⦘\nبْنُ", []),
    ("قَالَ: ٣ ثُمَّ", []),
    ("﴿يَا أَيُّهَا﴾ [المائدة: ٦] - الآيَةَ", []),
    ("(١) فِي نُسْخَةٍ", []),
    # A numbered chapter title is not a hadith (book 711, page 79).
    ("١ - [بَابُ مَعْرِفَةِ الإِيمَانِ] (١).", []),
    ("٢ - بَابُ الْوُضُوءِ", []),
    ("٣ - كِتَابُ الْحَيْضِ", []),
]


class MarkersTest(unittest.TestCase):
    def test_printed_forms(self):
        for text, expected in CASES:
            with self.subTest(text=text):
                self.assertEqual([(m.numbers, m.sub) for m in find_markers(text)], expected)

    def test_muslim_form(self):
        [m] = find_markers("١٦ - (١٥) حَدَّثَنَا")
        self.assertEqual((m.numbers, m.local, m.sub), ((15,), 16, None))

    def test_muslim_form_with_a_meem(self):
        for text, sub in [("١٦ - (١٥ م) حَدَّثَنَا", 0), ("١٦ - (١٥ م ٢) حَدَّثَنَا", 2)]:
            [m] = find_markers(text)
            self.assertEqual((m.numbers, m.local, m.sub), ((15,), 16, sub))

    def test_muslim_form_followed_by_a_comma(self):  # book 711, page 1286
        [m] = find_markers("٢١٣ - (٤٨٠)، وَحَدَّثَنَاهُ قُتَيْبَةُ")
        self.assertEqual((m.numbers, m.local), ((480,), 213))

    def test_a_local_number_is_never_read_as_the_hadith_number(self):
        for text in ("١٦ - (...) وَحَدَّثَنَا", "١٦ - (١٥ و ١٦) حَدَّثَنَا"):
            self.assertEqual(find_markers(text), [])

    def test_a_bracketed_number_that_opens_a_line_is_a_mark(self):  # pages 625 and 8980
        for text in ("(٢٢٤) حَدَّثَنَا", " (٢٢٤) حَدَّثَنَا", "فَقَامَ.\n(٣٠٠٨) ثُمَّ"):
            with self.subTest(text=text):
                [m] = find_markers(text)
                self.assertEqual((len(m.numbers), m.local, m.sub), (1, None, None))
                self.assertEqual((text[m.start], text[m.end - 1]), ("(", ")"))

    def test_a_bracketed_number_inside_a_line_or_a_footnote_mark_is_not(self):
        for text in ("السَّمَاءِ (٢٨٣٠) قَالَ", "فَقَامَ.\n(١) فِي نُسْخَةٍ", "١٦ - (...) وَحَدَّثَنَا"):
            with self.subTest(text=text):
                self.assertEqual(find_markers(text), [])

    def test_one_entry_may_print_two_hadith_numbers(self):  # page 5257
        [m] = find_markers("٢٥ - (١٦٩٧/ ١٦٩٨) حَدَّثَنَا")
        self.assertEqual((m.numbers, m.local, m.local_end), ((1697, 1698), 25, None))

    def test_one_mark_may_print_two_entry_numbers(self):  # page 1995
        [m] = find_markers("١٠٦/ ١٠٧ - (٧٣٠) حَدَّثَنَا")
        self.assertEqual((m.numbers, m.local, m.local_end), ((730,), 106, 107))

    def test_the_other_forms_have_no_local_number(self):
        self.assertEqual([m.local for m in find_markers("٤٠٨ - ٤٠٩ - حَدَّثَنَا")], [None])

    def test_two_markers_in_order(self):
        found = find_markers("٢٩٩ - «كُنْتُ ٣٠٠ - وَكَانَ")
        self.assertEqual([m.numbers for m in found], [(299,), (300,)])
        self.assertLess(found[0].start, found[1].start)

    def test_offsets_are_in_the_original_text(self):
        text = "قَالَ: «شَيْءٌ ٣٠٠ - وَكَانَ"
        [m] = find_markers(text)
        self.assertEqual(text[m.start:m.end].strip(), "٣٠٠ -")

    def test_strip_marks(self):
        bare, offsets = strip_marks("قَالَ")
        self.assertEqual((bare, offsets), ("قال", [0, 2, 3]))


if __name__ == "__main__":
    unittest.main()
