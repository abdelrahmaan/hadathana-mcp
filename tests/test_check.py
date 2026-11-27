from __future__ import annotations

import unittest

from build import relations, segments
from check import check_links, check_numbers, check_page
from helpers import OVERRIDES, fake_page, html, page


class CheckPageTest(unittest.TestCase):
    def test_clean_page_passes(self):
        self.assertEqual(check_page(html(516), page(516), segments([page(516)])), [])

    def test_pages_with_footnotes_split_links_and_headings_pass(self):
        for n, book in ((753, 1681), (119, 1681), (17, 1681), (80, 711), (9036, 711)):
            with self.subTest(page=n):
                parsed = page(n, book)
                self.assertEqual(check_page(html(n, book), parsed, segments([parsed])), [])

    def test_lost_link_is_reported(self):
        p = page(516)
        p["links"].pop()
        self.assertIn("links", " ".join(check_page(html(516), p, segments([p]))))

    def test_lost_text_is_reported(self):
        p = page(516)
        s = segments([p])
        p["body"] = p["body"][:-5]
        self.assertIn("text differs", " ".join(check_page(html(516), p, s)))

    def test_uncovered_text_is_reported(self):
        self.assertIn("uncovered", " ".join(check_page(html(516), page(516), segments([page(516)])[:-1])))

    def test_special_number_must_match(self):
        p = page(516)
        p["special_number"] = 298
        self.assertIn("298", " ".join(check_page(html(516), p, segments([p]))))


class CheckNumbersTest(unittest.TestCase):
    def test_misprint(self):
        s = segments([page(6042)])
        self.assertIn("3934", " ".join(check_numbers(s, [])))
        self.assertEqual(check_numbers(s, OVERRIDES), [])

    def test_ranges_and_shared_matn_are_in_order(self):
        for n in (516, 689, 332):
            self.assertEqual(check_numbers(segments([page(n)]), []), [])

    def test_a_gap_between_pages_is_not_a_missing_number(self):
        self.assertEqual(check_numbers(segments([page(332), page(516)]), []), [])

    def test_muslim_local_numbers(self):
        s = segments([page(n, 711) for n in (80, 81, 82, 83)])
        self.assertEqual(check_numbers(s, []), [])
        s[1]["local"] = 9
        self.assertIn("local", " ".join(check_numbers(s, [])))

    def test_muslim_may_print_an_earlier_number_again(self):
        pages = [fake_page(f"{local} - ({number}) حَدَّثَنَا.", page_id=i, book_id=711)
                 for i, (local, number) in enumerate([("١", "١٨١١"), ("٢", "١٣٦٥"), ("٣", "١٨١٢")], 1)]
        self.assertEqual(check_numbers(segments(pages), []), [])

    def test_a_muslim_number_that_skips_ahead_is_reported(self):
        s = segments([fake_page("١ - (٨) حَدَّثَنَا.\n٢ - (١٠) حَدَّثَنَا.", book_id=711)])
        self.assertIn("10", " ".join(check_numbers(s, [])))

    def test_muslim_routes_may_share_one_entry_number(self):  # pages 891 and 892 both print 61 - (332)
        s = segments([page(891, 711), page(892, 711)])
        self.assertEqual([x["local"] for x in s if x["local"]], [61, 61])
        self.assertEqual(check_numbers(s, []), [])

    def test_one_entry_may_carry_the_next_hadith(self):  # page 6576 prints 87 - (2106) then 87 - (2107)
        self.assertEqual(check_numbers(segments([page(6576, 711)]), []), [])

    def test_a_repeated_local_number_that_goes_back_is_reported(self):
        s = segments([fake_page("٦ - (٩) حَدَّثَنَا.\n٦ - (٨) حَدَّثَنَا.", book_id=711)])
        self.assertIn("local", " ".join(check_numbers(s, [])))

    def test_a_bare_number_may_go_back_and_keeps_the_entry_count(self):
        s = segments([fake_page("١ - (٩٢٨) حَدَّثَنَا.\n(٩٢٧) فَقَالَ.\n٢ - (٩٢٩) حَدَّثَنَا.", book_id=711)])
        self.assertEqual(check_numbers(s, []), [])

    def test_two_numbers_in_one_entry_are_both_counted(self):
        body = ("٢٤ - (١٦٩٦) حَدَّثَنَا.\n٢٥ - (١٦٩٧/ ١٦٩٨) حَدَّثَنَا.\n"
                "٢٥ - (١٦٩٧/ ١٦٩٨) حَدَّثَنَا.\n٢٦ - (١٦٩٩) حَدَّثَنَا.")
        self.assertEqual(check_numbers(segments([fake_page(body, book_id=711)]), []), [])

    def test_two_entry_numbers_in_one_mark_are_both_counted(self):
        body = "١٠٥ - (٧٣٠) حَدَّثَنَا.\n١٠٦/ ١٠٧ - (٧٣٠) حَدَّثَنَا.\n١٠٨ - (٧٣١) حَدَّثَنَا."
        self.assertEqual(check_numbers(segments([fake_page(body, book_id=711)]), []), [])

    def test_a_new_kitab_restarts_the_local_number(self):
        first = fake_page("٩ - (٢٢٤) حَدَّثَنَا", page_id=1, book_id=711)
        second = fake_page("١ - (٢٢٥) حَدَّثَنَا", page_id=2, book_id=711)
        first["path"], second["path"] = ["كتاب الإيمان"], ["كتاب الطهارة"]
        self.assertEqual(check_numbers(segments([first, second]), []), [])


class CheckLinksTest(unittest.TestCase):
    def test_relations_of_a_page_pass(self):
        s = segments([page(516)])
        self.assertEqual(check_links([page(516)], s, relations(s, [page(516)])), [])

    def test_relation_cycle_is_reported(self):
        s = segments([page(516)])
        r = relations(s, [page(516)])
        r.append({"from": s[0]["segment_id"], "to": s[2]["segment_id"], "type": "continues_matn"})
        self.assertIn("cycle", " ".join(check_links([page(516)], s, r)))

    def test_a_relation_to_nothing_is_reported(self):
        s = segments([page(516)])
        bad = [{"from": s[0]["segment_id"], "to": "1681:1:1", "type": "continues_matn"}]
        self.assertIn("1681:1:1", " ".join(check_links([page(516)], s, bad)))

    def test_page_marks_that_go_back_are_reported(self):
        first, second = fake_page("⦗٥⦘", page_id=1), fake_page("⦗٤⦘", page_id=2)
        first["page_marks"], second["page_marks"] = [{"number": 5}], [{"number": 4}]
        self.assertIn("page mark", " ".join(check_links([first, second], [], [])))


if __name__ == "__main__":
    unittest.main()
