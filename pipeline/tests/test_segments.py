from __future__ import annotations

import unittest

from build import relations, segments
from helpers import fake_page, nfc, page


def text_of(segment, pages):
    bodies = {p["page_id"]: p["body"] for p in pages}
    return "".join(bodies[page_id][a:b] for page_id, a, b in segment["spans"])


class SegmentsTest(unittest.TestCase):
    def test_one_matn_three_numbers(self):
        pages = [page(516)]
        s = segments(pages)
        self.assertEqual([x["numbers"] for x in s], [[299], [300], [301]])
        self.assertEqual(
            [(r["from"], r["to"], r["type"], r["status"]) for r in relations(s, pages)],
            [(s[1]["segment_id"], s[0]["segment_id"], "continues_matn", "auto"),
             (s[2]["segment_id"], s[1]["segment_id"], "continues_matn", "auto")],
        )
        self.assertTrue(nfc(text_of(s[1], pages)).startswith(nfc("وَكَانَ يَأْمُرُنِي")))
        self.assertNotIn("٣٠٠", text_of(s[1], pages))
        self.assertEqual(pages[0]["body"][s[1]["marker"][1]:s[1]["marker"][2]], "٣٠٠ -")

    def test_kinds(self):
        expect = {
            689: ["numbered"],
            332: ["numbered", "numbered"],
            13: ["numbered", "note"],
            119: ["heading", "chapter_text", "numbered", "unnumbered"],
            17: ["heading", "heading", "heading", "chapter_text"],
        }
        for n, kinds in expect.items():
            with self.subTest(page=n):
                self.assertEqual([x["kind"] for x in segments([page(n)])], kinds)
        self.assertEqual(segments([page(689)])[0]["numbers"], [408, 409])
        self.assertEqual(relations(segments([page(332)]), [page(332)]), [])

    def test_muslim_routes_stay_separate(self):
        pages = [page(n, 711) for n in (80, 81, 82, 83)]
        s = segments(pages)
        self.assertEqual([(x["local"], x["numbers"]) for x in s], [(1, [8]), (2, [8]), (3, [8]), (4, [8])])
        self.assertEqual({x["kitab"] for x in s}, {"كتاب الإيمان"})
        self.assertEqual(relations(s, pages), [])

    def test_a_numbered_chapter_title_is_a_heading(self):
        found = segments([page(79, 711)])
        self.assertEqual([x["kind"] for x in found], ["heading", "heading", "chapter_text"])
        self.assertEqual([x["numbers"] for x in found], [[], [], []])

    def test_a_chain_behind_a_list_mark_opens_its_own_narration(self):  # pages 18-19, the introduction
        pages = [page(18, 711), page(19, 711)]
        s = segments(pages)
        self.assertEqual(s[-1]["kind"], "unnumbered")
        self.assertFalse(s[-1]["open_start"])
        self.assertTrue(nfc(text_of(s[-1], pages)).startswith(nfc("• وَحَدَّثَنَا يَحْيَى")))
        self.assertNotIn("•", text_of(s[-2], pages))

    def test_a_listed_chain_after_a_tahwil_stays_in_its_narration(self):  # pages 8-9
        pages = [page(8, 711), page(9, 711)]
        s = segments(pages)
        self.assertEqual([x["kind"] for x in s], ["unnumbered"] * 2)
        self.assertTrue(nfc(text_of(s[1], pages)).startswith(nfc("(*) حَدَّثَنَا أَبُو بَكْرِ")))
        self.assertIn(nfc("• وَحَدَّثَنَا أَبُو بَكْرِ"), nfc(text_of(s[1], pages)))

    def test_a_bare_number_followed_by_a_chain_opens_its_own_narration(self):  # page 625
        pages = [page(625, 711)]
        s = segments(pages)
        self.assertEqual([x["numbers"] for x in s], [[224]])
        self.assertEqual(relations(s, pages), [])

    def test_a_bare_number_inside_a_story_continues_it(self):  # page 8980, Jabir's long narration
        pages = [page(8980, 711)]
        s = segments(pages)
        self.assertEqual([x["numbers"][0] for x in s], list(range(3006, 3015)))
        found = relations(s, pages)
        self.assertEqual(
            [(r["from"], r["to"]) for r in found], [(b["segment_id"], a["segment_id"]) for a, b in zip(s, s[1:])]
        )
        self.assertIn("bare_number_in_narration", {r["rule"] for r in found})

    def test_a_chain_verb_inside_the_quoted_matn_does_not_cut(self):  # page 8046
        pages = [page(8046, 711)]
        [only] = segments(pages)
        self.assertEqual((only["kind"], only["numbers"]), ("numbered", [2643]))
        self.assertIn(nfc("حَدَّثَنَا رَسُولُ اللهِ"), nfc(text_of(only, pages)))

    def test_a_line_starting_with_a_heading_word_inside_a_quote_stays(self):
        found = segments([fake_page("١ - حَدَّثَنَا «أَوَّلُهُ\nكِتَابُ اللهِ الْقِصَاصُ».\nبَابُ كَذَا")])
        self.assertEqual([x["kind"] for x in found], ["numbered", "heading"])

    def test_a_sentence_broken_by_a_page_mark_is_not_cut(self):
        for rest in ("أَخْبَرَنِي سَالِمٌ", "كِتَابَ اللهِ"):
            found = segments([fake_page(f"١ - حَدَّثَنَا زُهَيْرٌ قَالَ:\n⦗٢٩⦘\n{rest}")])
            self.assertEqual([x["kind"] for x in found], ["numbered"], rest)

    def test_a_finished_sentence_before_a_page_mark_lets_a_heading_start(self):
        found = segments([fake_page("١ - حَدَّثَنَا زُهَيْرٌ.\n⦗٢٩⦘\nبَابُ كَذَا")])
        self.assertEqual([x["kind"] for x in found], ["numbered", "heading"])

    def test_a_sentence_broken_by_the_page_end_is_not_cut(self):
        pages = [fake_page("١ - حَدَّثَنَا زُهَيْرٌ قَالَ:", page_id=1), fake_page("أَخْبَرَنِي سَالِمٌ", page_id=2)]
        self.assertEqual([x["kind"] for x in segments(pages)], ["numbered"])

    def test_a_comma_after_the_number_is_not_text(self):  # page 1286
        pages = [page(1286, 711)]
        [only] = segments(pages)
        self.assertEqual((only["kind"], only["local"]), ("numbered", 213))
        self.assertTrue(nfc(text_of(only, pages)).startswith(nfc("وَحَدَّثَنَاهُ")))

    def test_a_route_that_opens_with_it_is_a_new_chain(self):
        s = segments([fake_page("١ - (٥) حَدَّثَنَا زَيْدٌ.\nوَحَدَّثَنَاهُ عَمْرٌو بِهَذَا.")])
        self.assertEqual([x["kind"] for x in s], ["numbered", "unnumbered"])

    def test_a_report_runs_over_the_page_end(self):
        s = segments([fake_page("١ - حَدَّثَنَا «أَوَّلُ", page_id=1), fake_page("آخِرُهُ» .", page_id=2)])
        self.assertEqual([[sp[0] for sp in x["spans"]] for x in s], [[1, 2]])

    def test_gap_is_not_glued(self):
        s = segments([page(516), fake_page("وَانْتَهَى الْحَدِيثُ", page_id=900)])
        self.assertEqual((s[-1]["open_start"], s[-1]["kind"]), (True, "unnumbered"))
        self.assertEqual({sp[0] for x in s[:-1] for sp in x["spans"]}, {516})

    def test_a_quote_left_open_does_not_cross_a_gap(self):
        pages = [fake_page("١ - حَدَّثَنَا «أَوَّلُ", page_id=1), fake_page("٩ - حَدَّثَنَا غَيْرُهُ", page_id=9)]
        self.assertEqual(relations(segments(pages), pages), [])


if __name__ == "__main__":
    unittest.main()
