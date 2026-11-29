"""便の 1 行の記録（collector/x_run_record.py）と守りの止め（collector/x_account_guard.py）の試し."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from collector import x_account_guard as g  # noqa: E402
from collector import x_run_record as rr  # noqa: E402


class _FakeLocator:
    def __init__(self, n):
        self.n = n

    def count(self):
        return self.n


class _FakePage:
    def __init__(self, url, title="", body="", tweets=0, frames=()):
        self.url = url
        self._title = title
        self._body = body
        self._tweets = tweets
        self.frames = [type("F", (), {"url": u})() for u in frames]
        self.goto_calls = []

    def locator(self, _sel):
        return _FakeLocator(self._tweets)

    def title(self):
        return self._title

    def evaluate(self, _js):
        return self._body

    def goto(self, url, **_kw):
        self.goto_calls.append(url)

    def wait_for_timeout(self, _ms):
        pass


class RunRecordTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = Path(self.tmp.name) / "run_log.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def _row(self):
        return [json.loads(x) for x in self.log.read_text().splitlines()]

    def test_status_run_partial_failed(self):
        r = rr.RunRecord("t", youto=2, yotei=2, log_path=self.log)
        r.ok("a", 3)
        r.ok("b", 0, zero_confirmed=True)
        r.finish(0)
        r2 = rr.RunRecord("t", youto=2, yotei=2, log_path=self.log)
        r2.ok("a", 3)
        r2.fail("b", "Timeout")
        r2.finish(1)
        r3 = rr.RunRecord("t", youto=2, yotei=2, log_path=self.log)
        r3.fail("a", "x")
        r3.fail("b", "x")
        r3.finish(1)
        rows = self._row()
        self.assertEqual([x["status"] for x in rows], ["run", "partial", "failed"])
        self.assertEqual(rows[0]["honto_zero"], 1)
        self.assertEqual(rows[0]["fumei_zero"], 0)
        self.assertEqual(rows[1]["failed_targets"], ["b"])

    def test_unconfirmed_zero_is_partial_and_cut_counted(self):
        r = rr.RunRecord("t", youto=4, yotei=1, log_path=self.log)
        r.ok("q", 0)  # 確かめていない 0 件＝不明
        r.add_cut("fulltext_cap", 200)
        r.add_cut("none", 0)
        r.finish(0)
        row = self._row()[0]
        self.assertEqual(row["status"], "partial")
        self.assertEqual(row["fumei_zero"], 1)
        self.assertEqual(row["cut"], {"fulltext_cap": 200})
        self.assertEqual(row["cut_total"], 200)

    def test_finish_once(self):
        r = rr.RunRecord("t", youto=1, log_path=self.log)
        r.finish(0)
        r.finish(1)
        self.assertEqual(len(self._row()), 1)

    def test_job_from_env(self):
        os.environ["X_RUN_JOB"] = "com.influx.price-watch"
        try:
            r = rr.RunRecord("t", youto=4, log_path=self.log)
        finally:
            del os.environ["X_RUN_JOB"]
        self.assertEqual(r.job, "com.influx.price-watch")


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["X_GUARD_DIR"] = self.tmp.name

    def tearDown(self):
        del os.environ["X_GUARD_DIR"]
        self.tmp.cleanup()

    def test_classify(self):
        self.assertEqual(g.classify("https://x.com/account/access"), "lock")
        self.assertEqual(g.classify("https://x.com/i/flow/login"), None)  # 転送は別の数え
        self.assertEqual(g.classify("https://x.com/home", "", "Your account has been locked", False), "lock")
        # 投稿のある画面の本文の「凍結」「本人確認」では止めない
        self.assertIsNone(g.classify("https://x.com/search?q=a", "", "本人確認 アカウントは凍結されています", True))
        self.assertEqual(g.classify("https://x.com/x", "Verify you are human", "", False), "captcha")

    def test_check_page_trips_and_assert_stops(self):
        page = _FakePage("https://x.com/home", body="アカウントはロックされています")
        with self.assertRaises(g.XAccountDanger):
            g.check_page(page, "t")
        st = g.read_stop()
        self.assertEqual(st["kind"], "lock")
        with tempfile.TemporaryDirectory() as d:
            rec = rr.RunRecord("t", youto=4, log_path=Path(d) / "l.jsonl")
            with self.assertRaises(SystemExit) as cm:
                g.assert_not_stopped("t", rec)
            self.assertEqual(cm.exception.code, g.EXIT_GUARD_STOPPED)
            row = json.loads((Path(d) / "l.jsonl").read_text())
            self.assertEqual(row["status"], "skipped")

    def test_captcha_frame(self):
        page = _FakePage("https://x.com/home", frames=["https://client-api.arkoselabs.com/x"])
        self.assertEqual(g.inspect_page(page), "captcha")

    def test_normal_page_passes(self):
        page = _FakePage("https://x.com/search?q=a", body="本人確認", tweets=5)
        g.check_page(page, "t")
        self.assertIsNone(g.read_stop())

    def test_login_streak_recovers_then_trips(self):
        self.assertFalse(g.note_target("t", "a", True))
        self.assertFalse(g.note_target("t", "b", False))   # 後の口座で戻った＝数え直し
        self.assertFalse(g.note_target("t", "c", True))
        self.assertIsNone(g.read_stop())
        self.assertTrue(g.note_target("t", "d", True))     # 続く口座でも戻らない
        self.assertEqual(g.read_stop()["kind"], "login_redirect")

    def test_confirm_after_wall(self):
        page = _FakePage("https://x.com/i/flow/login")
        self.assertTrue(g.confirm_login_after_wall(page, "t", "q1", "https://x.com/i/flow/login",
                                                   is_wall=lambda u: "login" in u))
        self.assertEqual(page.goto_calls, ["https://x.com/home"])
        self.assertEqual(g.read_stop()["kind"], "login_redirect")

    def test_confirm_after_wall_recovered(self):
        page = _FakePage("https://x.com/home", tweets=3)
        self.assertFalse(g.confirm_login_after_wall(page, "t", "q1", "", is_wall=lambda u: "login" in u))
        self.assertIsNone(g.read_stop())

    def test_resume_keeps_file(self):
        g.trip("captcha", "t")
        kept = g.resume()
        self.assertTrue(kept.exists())
        self.assertIsNone(g.read_stop())


if __name__ == "__main__":
    unittest.main()
