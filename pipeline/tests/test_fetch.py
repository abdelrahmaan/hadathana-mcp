from __future__ import annotations

import contextlib
import gzip
import io
import json
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError

from fetch import fetch_many, fetch_one, main, narrator_jobs, parse_ranges

NO_WAIT = lambda seconds: None


class FetchTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)

    def test_ranges(self):
        self.assertEqual(parse_ranges("16,13,2237-2239\n"), [13, 16, 2237, 2238, 2239])

    def test_each_narrator_is_requested_once(self):
        link = lambda i: f'<a href="https://shamela.ws/narrator/{i}">x</a>'.encode()
        (self.tmp / "710.html.gz").write_bytes(b"saved")
        (self.tmp / "999.missing").touch()
        jobs = narrator_jobs([link(2472) + link(2) + link(710), link(2472) + link(128) + link(999)], self.tmp)
        self.assertEqual([dest.name for _, dest in jobs], ["128.html.gz", "2472.html.gz"])

    def test_refusal_stops_the_run(self):
        calls = []

        def get(url):
            calls.append(url)
            raise HTTPError(url, 403, "Forbidden", {}, None)

        jobs = [(f"u{i}", self.tmp / f"{i}.gz") for i in range(10)]
        block = self.tmp / "blocked.json"
        run = lambda at: fetch_many(jobs, block, get=get, sleep=NO_WAIT, now=lambda: at)
        self.assertEqual(run(1000), "stopped")
        self.assertEqual(run(1000 + 3600), "stopped")  # still cooling down
        self.assertEqual(calls, ["u0"])
        run(1000 + 25 * 3600)
        self.assertEqual(calls, ["u0", "u0"])

    def test_run_stops_at_the_limit(self):
        jobs = [(f"u{i}", self.tmp / f"{i}.gz") for i in range(5)]
        out = fetch_many(jobs, self.tmp / "b.json", get=lambda u: b"<html></html>", sleep=NO_WAIT, limit=2)
        self.assertEqual((out, len(list(self.tmp.glob("*.gz")))), ("limit", 2))

    def test_retries_count_toward_the_limit(self):
        calls = []

        def get(url):
            calls.append(url)
            return b"<html><div"

        jobs = [(f"u{i}", self.tmp / f"{i}.gz") for i in range(5)]
        out = fetch_many(jobs, self.tmp / "b.json", get=get, sleep=NO_WAIT, limit=4)
        self.assertEqual((out, len(calls)), ("limit", 4))

    def test_five_failures_in_a_row_stop_the_run(self):
        calls = []

        def get(url):
            calls.append(url)
            raise HTTPError(url, 400, "Bad", {}, None)

        jobs = [(f"u{i}", self.tmp / f"{i}.gz") for i in range(10)]
        out = fetch_many(jobs, self.tmp / "b.json", get=get, sleep=NO_WAIT)
        self.assertEqual((out, len(calls)), ("stopped", 5))

    def test_only_a_missing_narrator_is_remembered(self):
        def get(url):
            raise HTTPError(url, 404, "Not Found", {}, None)

        seen = []
        jobs = [
            ("https://shamela.ws/narrator/999", self.tmp / "999.html.gz"),
            ("https://shamela.ws/book/711/999999", self.tmp / "999999.html.gz"),
        ]
        out = fetch_many(jobs, self.tmp / "b.json", get=get, sleep=NO_WAIT, report=lambda u, s: seen.append(s))
        self.assertEqual((out, seen), ("done", ["missing", "missing"]))
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["999.missing"])

    def test_a_pause_separates_requests(self):
        waits = []
        jobs = [(f"u{i}", self.tmp / f"{i}.gz") for i in range(3)]
        fetch_many(jobs, self.tmp / "b.json", get=lambda u: b"<html></html>", sleep=waits.append)
        self.assertEqual(waits, [3.0, 3.0])

    def test_rate_limit_waits_then_succeeds(self):
        waits, answers = [], [HTTPError("u", 429, "Too Many", {}, None), b"<html></html>"]

        def get(url):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        self.assertEqual(fetch_one("u", self.tmp / "1.gz", get=get, sleep=waits.append), "fetched")
        self.assertEqual(waits, [30])

    def test_retry_after_is_honoured(self):
        waits, answers = [], [HTTPError("u", 503, "Busy", {"Retry-After": "7"}, None), b"<html></html>"]

        def get(url):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        fetch_one("u", self.tmp / "1.gz", get=get, sleep=waits.append)
        self.assertEqual(waits, [7])

    def test_challenge_header_is_a_refusal(self):
        def get(url):
            raise HTTPError(url, 503, "Busy", {"cf-mitigated": "challenge"}, None)

        self.assertEqual(fetch_one("u", self.tmp / "1.gz", get=get, sleep=NO_WAIT), "refused")

    def test_cut_off_response_is_not_saved(self):
        dest = self.tmp / "1.html.gz"
        self.assertEqual(fetch_one("u", dest, get=lambda u: b"<html><div", sleep=NO_WAIT), "failed")
        self.assertFalse(dest.exists())

    def test_saved_page_is_not_fetched_again(self):
        dest = self.tmp / "1.html.gz"
        self.assertEqual(fetch_one("u", dest, get=lambda u: b"<html></html>\n"), "fetched")
        self.assertEqual(fetch_one("u", dest, get=self.fail), "cached")
        self.assertEqual(gzip.decompress(dest.read_bytes()), b"<html></html>\n")

    def test_a_page_without_its_text_is_not_saved(self):
        for url, body in [
            ("https://shamela.ws/book/711/80", b'<html><div class="nass" data-page-id="79">x</div></html>'),
            ("https://shamela.ws/narrator/5", b"<html>please wait</html>"),
        ]:
            with self.subTest(url=url):
                dest = self.tmp / "x.html.gz"
                self.assertEqual(fetch_one(url, dest, get=lambda u: body, sleep=NO_WAIT), "failed")
                self.assertFalse(dest.exists())

    def test_an_empty_text_block_is_not_saved(self):
        body = b'<html><div class="nass" data-page-id="80">  \n </div></html>'
        dest = self.tmp / "80.html.gz"
        self.assertEqual(
            fetch_one("https://shamela.ws/book/711/80", dest, get=lambda u: body, sleep=NO_WAIT), "failed"
        )


class CommandTest(unittest.TestCase):
    ARGS = ["711", "--pages", "80-81", "--narrators"]

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)

    @staticmethod
    def site(url):
        if "/narrator/" in url:
            return "<html><div><b>الاسم</b>: فلان</div></html>".encode()
        page_id = url.rsplit("/", 1)[1]
        link = '<a href="https://shamela.ws/narrator/5">x</a>'
        return f'<html><div class="nass" data-page-id="{page_id}">{link}</div></html>'.encode()

    def run_command(self, get, *extra):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            main(self.ARGS + ["--data", str(self.tmp), *extra], get=get, sleep=NO_WAIT)
        return out.getvalue()

    def saved(self):
        return sorted(p.relative_to(self.tmp).as_posix() for p in self.tmp.rglob("*.html.gz"))

    def test_one_command_fetches_pages_then_their_narrators(self):
        self.assertIn("done", self.run_command(self.site))
        self.assertEqual(
            self.saved(),
            ["bronze/711/pages/80.html.gz", "bronze/711/pages/81.html.gz", "bronze/narrators/5.html.gz"],
        )
        self.assertIn("done", self.run_command(self.fail))  # a second run asks for nothing

    def test_pages_that_failed_before_are_asked_for_last(self):
        book = self.tmp / "bronze" / "711"
        book.mkdir(parents=True)
        (book / "fetch_log.jsonl").write_text(
            json.dumps({"url": "https://shamela.ws/book/711/80", "status": "failed", "at": 0}) + "\n"
        )
        calls = []

        def get(url):
            calls.append(url.rsplit("/", 1)[1])
            return self.site(url)

        self.ARGS = ["711", "--pages", "80-81"]
        self.run_command(get)
        self.assertEqual(calls, ["81", "80"])

    def test_the_run_limit_can_be_set(self):
        with self.assertRaises(SystemExit):
            self.run_command(self.site, "--limit", "1")
        self.assertEqual(self.saved(), ["bronze/711/pages/80.html.gz"])


if __name__ == "__main__":
    unittest.main()
