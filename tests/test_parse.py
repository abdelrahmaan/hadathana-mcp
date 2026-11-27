from __future__ import annotations

import gzip
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import parse
from helpers import FIXTURES, html, narrator_html, nfc, page
from parse import parse_narrator, parse_page


class ParsePageTest(unittest.TestCase):
    def test_page_516(self):
        p = page(516)
        self.assertEqual([l["id"] for l in p["links"]], ["5178", "2472", "6361", "128", "710", "3026"])
        self.assertEqual((p["special_number"], p["printed_page"], p["part"]), (299, "67", "1"))
        self.assertEqual(p["path"], ["كتاب الحيض", "باب مباشرة الحائض"])
        self.assertEqual((p["book_id"], p["page_id"], p["next_page_id"]), (1681, 516, 517))

    def test_link_split_by_page_mark(self):  # page 119
        p = page(119)
        self.assertEqual(len(p["links"]), 10)
        link = next(l for l in p["links"] if l["id"] == "5561")
        self.assertEqual(nfc(p["body"][link["start"]:link["end"]]), nfc("مُحَمَّدُ\n⦗٢٣⦘\nبْنُ الْحَسَنِ الْوَاسِطِيُّ، "))
        self.assertEqual([m["number"] for m in p["page_marks"]], [23])
        mark = p["page_marks"][0]
        self.assertEqual(p["body"][mark["start"]:mark["end"]], "⦗٢٣⦘")

    def test_muslim_page(self):
        p = page(100, 711)
        self.assertEqual([l["id"] for l in p["links"]], ["3889", "5820", "5577", "2638", "3004", "1091"])
        self.assertEqual((p["special_number"], p["printed_page"], p["part"]), (15, "33", "1"))

    def test_footnotes_are_not_body(self):  # page 753
        p = page(753)
        self.assertTrue(p["footnotes"].strip())
        self.assertNotIn(p["footnotes"].strip()[:40], p["body"])

    def test_site_buttons_are_not_text(self):
        self.assertNotIn("<", page(516)["body"])
        self.assertTrue(page(516)["body"].strip().startswith("٢٩٩ - "))

    def test_quoted_spans_point_into_the_body(self):
        p = page(516)
        self.assertTrue(p["quoted"])
        for start, end in p["quoted"]:
            self.assertTrue(0 <= start < end <= len(p["body"]))

    def test_no_book_text(self):
        with self.assertRaisesRegex(ValueError, "page 5"):
            parse_page("<html></html>", 1681, 5)

    def test_empty_book_text(self):
        with self.assertRaisesRegex(ValueError, "page 5"):
            parse_page('<html><div class="nass" data-page-id="5"> </div></html>', 1681, 5)

    def test_a_page_that_is_all_footnote(self):  # book 711, page 9036
        p = page(9036, 711)
        self.assertEqual(p["body"].strip(), "")
        self.assertTrue(p["footnotes"].strip())

    def test_another_pages_text_is_not_accepted(self):
        with self.assertRaisesRegex(ValueError, "page 517"):
            parse_page(html(516), 1681, 517)


class ParseNarratorTest(unittest.TestCase):
    def test_narrator(self):
        narrator = parse_narrator(narrator_html("2472"), "2472")
        self.assertIn("سفيان بن سعيد", narrator["name"])
        self.assertEqual(narrator["id"], "2472")
        self.assertIn("الرتبة عند ابن حجر", narrator["fields"])
        self.assertTrue(narrator["jarh_wa_tadil"][0]["quotes"])

    def test_empty_profile(self):
        with self.assertRaisesRegex(ValueError, "narrator 7"):
            parse_narrator("<html><h1>x</h1></html>", "7")


class ParseMainTest(unittest.TestCase):
    def test_an_unreadable_profile_stops_and_keeps_the_last_narrators(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            (data / "bronze/1681/pages").mkdir(parents=True)
            shutil.copy(FIXTURES / "1681-516.html.gz", data / "bronze/1681/pages/516.html.gz")
            (data / "bronze/narrators").mkdir()
            (data / "bronze/narrators/7.html.gz").write_bytes(gzip.compress("<html><h1>x</h1></html>".encode()))
            kept = data / "silver/narrators.jsonl"
            kept.parent.mkdir()
            kept.write_text('{"id": "7"}\n', encoding="utf-8")
            with mock.patch.object(sys, "argv", ["parse.py", "1681", "--data", folder]):
                with self.assertRaises(SystemExit) as stop:
                    parse.main()
            self.assertEqual(stop.exception.code, 1)
            self.assertEqual(kept.read_text(encoding="utf-8"), '{"id": "7"}\n')


if __name__ == "__main__":
    unittest.main()
