"""週 1 のバズ集め（x_search_collect_twittora.py）の終了コードと 1 行の記録の試し（P-ENV-335 監査 ②-1・2026-11-29）.

偽の playwright と偽の collect_query で、
  全部失敗 → 終了 1・failed（11/9 の「0 件・成功」を繰り返さない）
  一部失敗 → 終了 3・partial（打ち直さない）
  ログイン壁＋ホームでも転送 → 終了 4・守りの札
  警告の画面 → 終了 4・守りの札
  札がある → 終了 5・skipped
を確かめる。Docker の中で回す（xai_sdk などが要る）。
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

try:
    import x_search_collect_twittora as m  # noqa: E402
    from collector import x_account_guard as g  # noqa: E402
    IMPORT_ERR = None
except Exception as exc:  # noqa: BLE001  ホストで依存が無い時は飛ばす
    IMPORT_ERR = exc


class _Page:
    def __init__(self):
        self.url = "https://x.com/search?q=a"

    def goto(self, url, **_kw):
        self.url = url

    def wait_for_timeout(self, _ms):
        pass

    def locator(self, _s):
        return types.SimpleNamespace(count=lambda: 0)

    def title(self):
        return ""

    def evaluate(self, _js):
        return ""

    frames = []


def _fake_playwright(page):
    ctx = types.SimpleNamespace(add_cookies=lambda c: None, new_page=lambda: page, close=lambda: None)
    br = types.SimpleNamespace(new_context=lambda **k: ctx, close=lambda: None)
    pw = types.SimpleNamespace(chromium=types.SimpleNamespace(launch=lambda **k: br), stop=lambda: None)
    mod = types.ModuleType("playwright.sync_api")
    mod.sync_playwright = lambda: types.SimpleNamespace(start=lambda: pw)
    return mod


@unittest.skipIf(IMPORT_ERR is not None, f"依存が無い: {IMPORT_ERR}")
class CollectExitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.log = d / "run_log.jsonl"
        self.env = mock.patch.dict(os.environ, {"X_RUN_LOG": str(self.log), "X_GUARD_DIR": str(d / "guard")})
        self.env.start()
        self.page = _Page()
        self.patches = [
            mock.patch.dict(sys.modules, {"playwright.sync_api": _fake_playwright(self.page)}),
            mock.patch.object(m.fetch_bookmarks, "load_cookies", lambda p: []),
            mock.patch.object(m.time, "sleep", lambda s: None),
            mock.patch.object(m, "apply_syndication_pass", lambda rows, cap: {
                "rescued_article": 0, "rescued_text": 0, "normalized": 0, "unchanged": 0, "failed": 0}),
        ]
        for p in self.patches:
            p.start()
        self.argv = mock.patch.object(sys, "argv", ["x", "--queries", "q1", "q2", "q3", "--no-ja-split",
                                                    "--output-dir", str(d / "out")])
        self.argv.start()

    def tearDown(self):
        for p in self.patches + [self.argv, self.env]:
            p.stop()
        self.tmp.cleanup()

    def _row(self):
        return json.loads(self.log.read_text().splitlines()[-1])

    def _run(self, fake_cq):
        with mock.patch.object(m, "collect_query", fake_cq):
            return m.main()

    def test_all_failed_is_exit1(self):
        def cq(*a, **k):
            raise RuntimeError("net::ERR_NAME_NOT_RESOLVED")
        self.assertEqual(self._run(cq), 1)
        row = self._row()
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["fails"], 3)

    def test_partial_failed_is_exit3(self):
        def cq(page, q, *a, **k):
            if q == "q2":
                raise RuntimeError("Timeout")
            m.LAST_QUERY["zero_confirmed"] = False
            return [{"id": q, "likes": 10, "content": "x", "impressions": 1, "author": "a",
                     "posted_at": "", "url": "u"}]
        self.assertEqual(self._run(cq), 3)
        row = self._row()
        self.assertEqual(row["status"], "partial")
        self.assertEqual(row["failed_targets"], ["'q2' [top]"])
        self.assertEqual(row["toreta"], 2)

    def test_wall_twice_trips_guard(self):
        def cq(page, *a, **k):
            page.url = "https://x.com/i/flow/login"
            raise m.LoginWallError("wall")

        def goto(url, **_kw):
            self.page.url = "https://x.com/i/flow/login"  # ホームでも転送
        self.page.goto = goto
        self.assertEqual(self._run(cq), 4)
        self.assertEqual(g.read_stop()["kind"], "login_redirect")
        self.assertEqual(self._row()["guard"], "login_redirect")

    def test_danger_trips_guard(self):
        def cq(page, *a, **k):
            g.trip("lock", "t", "https://x.com/account/access")
            raise g.XAccountDanger("lock", "https://x.com/account/access")
        self.assertEqual(self._run(cq), 4)
        self.assertEqual(self._row()["guard"], "lock")

    def test_danger_stops_refetch(self):
        # 札で止めた後に、本文の取り直しで個別の投稿を開かない（2026-11-29 Codex 読み直し P1）
        def cq(page, q, *a, **k):
            if q == "q1":
                m.LAST_QUERY["zero_confirmed"] = False
                return [{"id": "1", "likes": 10, "content": "", "impressions": 1, "author": "a",
                         "posted_at": "", "url": "https://x.com/a/status/1"}]
            g.trip("lock", "t", "https://x.com/account/access")
            raise g.XAccountDanger("lock", "https://x.com/account/access")
        opened = []
        with mock.patch.object(m, "refetch_content", lambda page, url: opened.append(url) or ""):
            self.assertEqual(self._run(cq), 4)
        self.assertEqual(opened, [])
        self.assertEqual(self._row()["cut"].get("refetch_cap"), 1)

    def test_stop_file_skips(self):
        g.trip("captcha", "t")
        with self.assertRaises(SystemExit) as cm:
            self._run(lambda *a, **k: [])
        self.assertEqual(cm.exception.code, 5)
        self.assertEqual(self._row()["status"], "skipped")



try:
    from collector import x_collector as xc  # noqa: E402
    XC_ERR = None
except Exception as exc:  # noqa: BLE001
    XC_ERR = exc


@unittest.skipIf(XC_ERR is not None, f"依存が無い: {XC_ERR}")
class SafeCollectorGuardTest(unittest.TestCase):
    """週 1 のリサーチと投資の見張りが使う部品は、札があれば X を開かない（P-ENV-335 §9）."""

    def test_stop_file_blocks_without_browser(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"X_GUARD_DIR": d}), \
                mock.patch.object(xc, "sync_playwright", side_effect=AssertionError("開いてはいけない")):
            g.trip("lock", "t")
            res = xc.SafeXCollector(profile_path=d).collect("https://x.com/search?q=a")
        self.assertEqual(res.status, "blocked")
        self.assertEqual(res.error_type, "guard_stop")


if __name__ == "__main__":
    unittest.main()
