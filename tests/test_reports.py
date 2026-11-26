from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from build import relations, reports, review, segments
from helpers import FIXTURES, OVERRIDES, ROOT, fake_page, nfc, page
from names import clean, plain


def reports_of(parsed, overrides=()):
    parts = segments([parsed])
    return reports(parts, relations(parts, [parsed]), [parsed], list(overrides))


def build(n, overrides=(), book=1681):
    return reports_of(page(n, book), overrides)


def run_build_to_bytes() -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        pages = Path(folder) / "bronze" / "1681" / "pages"
        pages.mkdir(parents=True)
        for fixture in FIXTURES.glob("1681-*.html.gz"):
            shutil.copy(fixture, pages / fixture.name.split("-", 1)[1])
        for script in ("parse.py", "build.py"):
            subprocess.run(
                [sys.executable, str(ROOT / script), "1681", "--data", folder], check=True, capture_output=True
            )
        gold = Path(folder) / "gold" / "shamela_v2" / "1681"
        return b"".join((gold / f"{name}.jsonl").read_bytes() for name in ("segments", "relations", "reports"))


class ReviewTest(unittest.TestCase):
    def test_every_review_line_starts_in_arabic(self):
        sheet = review(build(516) + build(100, book=711) + build(119) + build(4511, OVERRIDES))
        for line in sheet.splitlines():
            content = line.lstrip("#- ")
            if content:
                self.assertTrue("\u0600" <= content[0] <= "\u06ff", line)
        for expected in ("299", "300", "301", "5178", "2472", "https://shamela.ws/book/711/100", "مشكوك"):
            self.assertIn(expected, sheet)


class NamesTest(unittest.TestCase):
    def test_name_forms(self):
        for raw, cleaned, bare in [
            ("(1)يَحْيَى بْنُ بُكَيْرٍ", "يَحْيَى بْنُ بُكَيْرٍ", "يحيى بن بكير"),
            ("اللَّيْثُ،", "اللَّيْثُ", "الليث"),
            ("سُفْيانُ(2)", "سُفْيانُ", "سفيان"),
        ]:
            self.assertEqual((clean(raw), plain(clean(raw))), (cleaned, bare))


class ReportsTest(unittest.TestCase):
    def test_report_516(self):
        [r] = build(516)
        self.assertEqual(r["numbers"], [299, 300, 301])
        self.assertEqual([n["rawi_id"] for n in r["narrators"]], ["5178", "2472", "6361", "128", "710", "3026"])
        self.assertEqual({n["zone"] for n in r["narrators"]}, {"sanad"})
        self.assertEqual(plain(r["narrators"][1]["before_text"]), "قال: حدثنا")
        self.assertEqual(plain(r["narrators"][0]["before_text"]), "حدثنا")
        self.assertEqual([p["number"] for p in r["parts"]], [299, 300, 301])
        self.assertEqual(len(r["segment_ids"]), 3)
        self.assertEqual(r["path"], ["كتاب الحيض", "باب مباشرة الحائض"])
        self.assertTrue(plain(r["text"]).startswith("حدثنا قبيصة قال: حدثنا سفيان"))
        self.assertNotIn("٣٠٠", r["text"])

    def test_report_119(self):
        numbered, other = build(119)
        self.assertEqual(
            nfc(numbered["narrators"][1]["name_in_chain_clean"]), nfc("مُحَمَّدُ بْنُ الْحَسَنِ الْوَاسِطِيُّ")
        )
        self.assertNotIn("⦗", numbered["text"])
        self.assertEqual(
            [n["rawi_id"] for n in other["narrators"]], ["17553", "5495", "4210", "2472", "2956", "5361"]
        )
        self.assertEqual(
            [n["role"] for n in other["narrators"][:3]], ["book_transmission", "book_transmission", "narrator"]
        )
        self.assertEqual(other["numbers"], [])

    def test_a_quote_mark_inside_a_link_is_not_part_of_the_name(self):
        [r] = build(102, book=711)
        jabir = r["narrators"][-1]
        self.assertEqual((jabir["rawi_id"], jabir["zone"]), ("1091", "sanad"))
        self.assertEqual(plain(jabir["name_in_chain_clean"]), "جابر")

    def test_overrides_keep_the_printed_value(self):
        second = build(6042, OVERRIDES)[1]
        self.assertEqual((second["numbers"], second["parts"][0]["number_printed"]), ([4034], 3934))
        n = next(n for r in build(4511, OVERRIDES) for n in r["narrators"] if n["rawi_id"] == "2478")
        self.assertEqual((n["id_status"], n["suggested_id"]), ("flagged", "2472"))

    def test_a_corrected_id_keeps_the_pages_id(self):
        override = {"type": "narrator", "book": 1681, "page": 4511, "shamela_id": "2478",
                    "status": "corrected", "suggested_id": "2472", "evidence": "e"}
        found = {n.get("shamela_id"): n for r in build(4511, [override]) for n in r["narrators"]}
        self.assertEqual((found["2478"]["rawi_id"], found["2478"]["id_status"]), ("2472", "corrected"))

    def test_an_override_of_another_book_is_ignored(self):
        override = {"type": "narrator", "book": 711, "page": 4511, "shamela_id": "2478",
                    "status": "flagged", "suggested_id": "2472", "evidence": "e"}
        self.assertEqual({n["id_status"] for r in build(4511, [override]) for n in r["narrators"]}, {"page_link"})

    def test_muslim_report(self):
        [r] = build(100, book=711)
        self.assertEqual((r["numbers"], r["parts"][0]["local_number"]), ([15], 16))
        self.assertEqual([n["rawi_id"] for n in r["narrators"]], ["3889", "5820", "5577", "2638", "3004", "1091"])

    def test_placeholder_id_is_null(self):
        [r] = reports_of(fake_page("حَدَّثَنَا امْرَأَةٌ", links=[("2", "امْرَأَةٌ")]))
        n = r["narrators"][0]
        self.assertEqual((n["rawi_id"], n["shamela_id"], n["id_status"]), (None, "2", "unlinked"))
        self.assertEqual(n["zone"], "unknown")

    def test_null_ids_are_never_merged(self):
        [r] = reports_of(fake_page("حَدَّثَنَا امْرَأَةٌ وَغَيْرُهُ", links=[("2", "امْرَأَةٌ"), ("2", "غَيْرُهُ")]))
        self.assertEqual(len(r["narrators"]), 2)

    def test_a_quote_that_never_closes_is_flagged(self):
        [r] = reports_of(fake_page("١ - حَدَّثَنَا «أَوَّلُهُ"))
        self.assertIn("unbalanced_quotes", r["flags"])
        self.assertEqual(build(516)[0]["flags"], [])
        self.assertIn("«", review([r]))
        self.assertIn("علامات التنصيص", review([r]))

    def test_muslims_transmitter_is_not_a_chain_narrator(self):  # page 5584
        found = [(r, n) for r in build(5584, book=711) for n in r["narrators"] if n["rawi_id"] == "16352"]
        [(report, narrator)] = found
        self.assertEqual(narrator["role"], "book_transmission")
        self.assertIn("transmitter_addition", report["flags"])

    def test_the_introduction_is_flagged(self):
        parsed = fake_page("حَدَّثَنَا زَيْدٌ.", book_id=711)
        parsed["path"] = ["مقدمة"]
        [r] = reports_of(parsed)
        self.assertEqual(r["flags"], ["introduction"])
        self.assertIn("مقدمة الكتاب", review([r]))

    def test_same_input_same_bytes(self):
        first = run_build_to_bytes()
        self.assertTrue(first)
        self.assertEqual(first, run_build_to_bytes())


if __name__ == "__main__":
    unittest.main()
