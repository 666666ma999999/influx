"""毎朝のブックマーク（fetch_bookmarks.py）の 1 行の記録・守りの札・隠す指定の試し（P-ENV-335・2026-11-29）.

偽の playwright で、
  投稿が出た（全部既知）→ 終了 0・不明の 0 件（本当に 0 件は結果なしの印を見た時だけ・2026-11-29 Codex 読み直し）
  投稿が出ず結果なしの印も無い → 終了 0・partial（不明の 0 件）
  ログイン転送＋ホームでも転送 → 終了 20・守りの札
  警告の画面 → 終了 4・守りの札
  札がある → 終了 5・skipped・ブラウザを開かない
  起動の指定に隠す指定（AutomationControlled）を渡さない（案 2・A4）
を確かめる。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

import fetch_bookmarks as m  # noqa: E402
from collector import x_account_guard as g  # noqa: E402


class _Loc:
    def __init__(self, n):
        self._n = n

    def count(self):
        return self._n


class _Page:
    def __init__(self, url_after="https://x.com/i/bookmarks", tweets=True, empty=False, body=""):
        self.url = ""
        self.url_after = url_after
        self.tweets = tweets
        self.empty = empty
        self.body = body
        self.frames = []

    def goto(self, url, **_kw):
        self.url = self.url_after if "bookmarks" in url else url

    def wait_for_timeout(self, _ms):
        pass

    def wait_for_selector(self, _s, **_kw):
        if not self.tweets:
            raise TimeoutError("no tweet")

    def locator(self, sel):
        if "empty" in sel:
            return _Loc(1 if self.empty else 0)
        return _Loc(1 if self.tweets else 0)

    def title(self):
        return ""

    def evaluate(self, js):
        return self.body if "innerText" in js or "body" in js else None

    def query_selector(self, _s):
        return None

    def reload(self):
        pass


def _fake_pw(page, seen_args):
    ctx = types.SimpleNamespace(add_cookies=lambda c: None, new_page=lambda: page, close=lambda: None,
                                on=lambda *a: None, pages=[page])

    def launch(**kw):
        seen_args.append(kw)
        return types.SimpleNamespace(new_context=lambda **k: ctx, close=lambda: None)

    pw = types.SimpleNamespace(chromium=types.SimpleNamespace(launch=launch), stop=lambda: None)
    mod = types.ModuleType("playwright.sync_api")
    mod.sync_playwright = lambda: types.SimpleNamespace(start=lambda: pw)
    return mod


class BookmarksRecordTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.d = d
        self.log = d / "run_log.jsonl"
        self.launch_args: list = []
        self.patches = [
            mock.patch.dict(os.environ, {"X_RUN_LOG": str(self.log), "X_GUARD_DIR": str(d / "guard")}),
            mock.patch.object(m, "load_cookies", lambda p: []),
            mock.patch.object(m.time, "sleep", lambda s: None),
            mock.patch.object(m, "scrape_bookmarks_from_dom", lambda page: []),
            mock.patch.object(sys, "argv", ["x", "--out", str(d / "bm.jsonl"), "--max-empty-batches", "1"]),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def _row(self):
        return json.loads(self.log.read_text().splitlines()[-1])

    def _run(self, page):
        with mock.patch.dict(sys.modules, {"playwright.sync_api": _fake_pw(page, self.launch_args)}):
            try:
                m.main()
                return 0
            except SystemExit as e:
                return e.code

    def test_seen_all_known_is_unknown_zero(self):
        self.assertEqual(self._run(_Page()), 0)
        row = self._row()
        self.assertEqual(row["fumei_zero"], 1)
        self.assertEqual(row["honto_zero"], 0)
        self.assertEqual(row["script"], "fetch_bookmarks")
        self.assertEqual(row["youto"], 2)

    def test_no_tweets_no_empty_mark_is_unknown_zero(self):
        self.assertEqual(self._run(_Page(tweets=False)), 0)
        row = self._row()
        self.assertEqual(row["fumei_zero"], 1)
        self.assertEqual(row["status"], "partial")

    def test_no_tweets_with_empty_mark_is_true_zero(self):
        self._run(_Page(tweets=False, empty=True))
        self.assertEqual(self._row()["honto_zero"], 1)

    def test_login_redirect_twice_trips_guard(self):
        page = _Page(url_after="https://x.com/i/flow/login")
        page.goto = lambda url, **k: setattr(page, "url", "https://x.com/i/flow/login")
        self.assertEqual(self._run(page), 20)
        self.assertEqual(g.read_stop()["kind"], "login_redirect")
        self.assertEqual(self._row()["guard"], "login_redirect")

    def test_lock_page_trips_guard_exit4(self):
        self.assertEqual(self._run(_Page(url_after="https://x.com/account/access")), 4)
        self.assertEqual(g.read_stop()["kind"], "lock")
        self.assertEqual(self._row()["guard"], "lock")

    def test_stop_file_skips_without_browser(self):
        g.trip("captcha", "t")
        self.assertEqual(self._run(_Page()), 5)
        self.assertEqual(self._row()["status"], "skipped")
        self.assertEqual(self.launch_args, [])

    def test_no_stealth_flag_on_launch(self):
        self._run(_Page())
        self.assertEqual(len(self.launch_args), 1)
        self.assertNotIn("AutomationControlled", json.dumps(self.launch_args[0]))


if __name__ == "__main__":
    unittest.main()
