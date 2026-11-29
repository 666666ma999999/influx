"""30 人の見回り（x_watchlist_tracer.py）の終了コードと 1 行の記録の試し（P-ENV-335 監査 ②-2・2026-11-29）.

一部の人の失敗 → 終了 3・partial・失敗した人の名前が記録に残る（1stegon_ai が 398 回失敗でも知らせ無しだった件）
続く 2 人でもログイン画面への転送 → 終了 4・守りの札
Docker の中で回す（playwright・tier3_posting が要る）。
"""
from __future__ import annotations

import contextlib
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

if "tier3_posting.shared.cookie_crypto" not in sys.modules:
    try:
        import tier3_posting.shared.cookie_crypto  # noqa: F401  xstock-vnc の箱にだけある
    except ImportError:  # 試しの箱（xstock）には無い＝合鍵を読む部品だけ偽物にする（試しでは呼ばない）
        _cc = types.ModuleType("tier3_posting.shared.cookie_crypto")
        _cc.load_cookies_or_raise = lambda p: []
        for _n in ("tier3_posting", "tier3_posting.shared"):
            sys.modules.setdefault(_n, types.ModuleType(_n))
        sys.modules["tier3_posting.shared.cookie_crypto"] = _cc

try:
    import x_watchlist_tracer as m  # noqa: E402
    from collector import x_account_guard as g  # noqa: E402
    IMPORT_ERR = None
except Exception as exc:  # noqa: BLE001
    IMPORT_ERR = exc


def _fake_pw():
    page = types.SimpleNamespace()
    ctx = types.SimpleNamespace(add_cookies=lambda c: None, new_page=lambda: page)
    br = types.SimpleNamespace(new_context=lambda **k: ctx, close=lambda: None)
    p = types.SimpleNamespace(chromium=types.SimpleNamespace(launch=lambda **k: br))

    @contextlib.contextmanager
    def cm():
        yield p
    return cm


@unittest.skipIf(IMPORT_ERR is not None, f"依存が無い: {IMPORT_ERR}")
class TracerExitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.log = d / "run_log.jsonl"
        self.patches = [
            mock.patch.dict(os.environ, {"X_RUN_LOG": str(self.log), "X_GUARD_DIR": str(d / "guard")}),
            mock.patch.object(m, "sync_playwright", _fake_pw()),
            mock.patch.object(m, "load_config", lambda: {"handles": [{"handle": "a"}, {"handle": "b"}, {"handle": "c"}]}),
            mock.patch.object(m, "load_recent_snapshots", lambda: {}),
            mock.patch.object(m, "load_cookies_or_raise", lambda p: []),
            mock.patch.object(m, "OUT_DIR", d / "out"),
            mock.patch.object(m, "fill_full_text", lambda *a: None),
            mock.patch.object(m, "detect", lambda *a: []),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def _row(self):
        return json.loads(self.log.read_text().splitlines()[-1])

    @staticmethod
    def _post(h):
        return [{"tweet_id": h, "handle": h, "is_repost": False, "text": "x"}]

    def test_partial(self):
        def sp(page, h, n):
            if h == "b":
                raise TimeoutError("no article")
            return self._post(h)
        with mock.patch.object(m, "scrape_profile", sp):
            self.assertEqual(m.main(), 3)
        row = self._row()
        self.assertEqual(row["status"], "partial")
        self.assertEqual(row["failed_targets"], ["b"])
        self.assertEqual(row["ok_targets"], ["a", "c"])

    def test_wall_twice_trips(self):
        def sp(page, h, n):
            if h == "a":
                return self._post(h)
            raise m._LoginWall("https://x.com/i/flow/login")
        with mock.patch.object(m, "scrape_profile", sp):
            self.assertEqual(m.main(), 4)
        self.assertEqual(g.read_stop()["kind"], "login_redirect")
        self.assertEqual(self._row()["guard"], "login_redirect")

    def test_one_wall_recovered_no_trip(self):
        def sp(page, h, n):
            if h == "b":
                raise m._LoginWall("https://x.com/i/flow/login")
            return self._post(h)
        with mock.patch.object(m, "scrape_profile", sp):
            self.assertEqual(m.main(), 3)
        self.assertIsNone(g.read_stop())

    def test_all_ok(self):
        with mock.patch.object(m, "scrape_profile", lambda page, h, n: self._post(h)):
            self.assertEqual(m.main(), 0)
        self.assertEqual(self._row()["status"], "run")


if __name__ == "__main__":
    unittest.main()
