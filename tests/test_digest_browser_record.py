"""週 1 の検索語の台帳（bookmarks_keyword_digest_collect_browser.py）の 1 行の記録と守りの札の試し（P-ENV-335・2026-11-29）.

偽の playwright と偽の collect_for_cluster で、
  一部のクラスタの失敗 → 終了 0（包みは fail-soft）・partial・失敗したクラスタの名前
  続く 2 つでログイン転送 → 終了 4・守りの札・残りのクラスタは開かない
  警告の画面 → 終了 4
  札がある → 終了 5・skipped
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

import bookmarks_keyword_digest_collect_browser as m  # noqa: E402
from collector import x_account_guard as g  # noqa: E402


def _fake_pw():
    page = types.SimpleNamespace(url="https://x.com/search?q=a")
    ctx = types.SimpleNamespace(add_cookies=lambda c: None, new_page=lambda: page, close=lambda: None)
    br = types.SimpleNamespace(new_context=lambda **k: ctx, close=lambda: None)
    pw = types.SimpleNamespace(chromium=types.SimpleNamespace(launch=lambda **k: br), stop=lambda: None)
    mod = types.ModuleType("playwright.sync_api")
    mod.sync_playwright = lambda: types.SimpleNamespace(start=lambda: pw)
    return mod


class DigestRecordTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.log = d / "run_log.jsonl"
        inbox = d / "inbox"
        inbox.mkdir()
        clusters = [{"cluster_id": c, "name": c, "queries": [{"id": c, "q": c}]} for c in ("c1", "c2", "c3")]
        (inbox / "latest_snapshot.json").write_text(json.dumps({"active_clusters": clusters}), encoding="utf-8")
        self.patches = [
            mock.patch.dict(os.environ, {"X_RUN_LOG": str(self.log), "X_GUARD_DIR": str(d / "guard")}),
            mock.patch.dict(sys.modules, {"playwright.sync_api": _fake_pw()}),
            mock.patch.object(m.fetch_bookmarks, "load_cookies", lambda p: []),
            mock.patch.object(m.time, "sleep", lambda s: None),
            mock.patch.object(sys, "argv", ["x", "--inbox", str(inbox), "--run-id", "t"]),
        ]
        for p in self.patches:
            p.start()
        self.opened: list = []

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def _row(self):
        return json.loads(self.log.read_text().splitlines()[-1])

    def _run(self, fake):
        def wrapped(page, cluster, *a, **k):
            self.opened.append(cluster["cluster_id"])
            m.LAST_CLUSTER.clear()  # 本物の collect_for_cluster と同じく 1 塊ごとに空にする
            return fake(page, cluster)
        with mock.patch.object(m, "collect_for_cluster", wrapped):
            try:
                return m.main()
            except SystemExit as e:
                return e.code

    def test_partial(self):
        def f(page, cl):
            if cl["cluster_id"] == "c2":
                raise RuntimeError("Timeout")
            return [{"url": "u"}]
        self.assertEqual(self._run(f), 0)
        row = self._row()
        self.assertEqual(row["status"], "partial")
        self.assertEqual(row["failed_targets"], ["c2"])
        self.assertEqual(row["yotei"], 3)

    def test_cap_reached_and_scroll_cap_are_cut(self):
        # 上限ちょうどで止めた・下へ送る回数の上限に届いた＝上限で切れた数に入れる（2026-11-29 Codex 読み直し）
        def f(page, cl):
            if cl["cluster_id"] == "c1":
                m.LAST_CLUSTER["cap_reached"] = 1
            if cl["cluster_id"] == "c2":
                m.LAST_CLUSTER["scroll_cap"] = 1
            return [{"url": "u"}]
        self.assertEqual(self._run(f), 0)
        self.assertEqual(self._row()["cut"], {"per_cluster_cap_reached": 1, "max_scrolls_per_query": 1})

    def test_wall_twice_trips_and_stops(self):
        def f(page, cl):
            raise m.LoginWallError("wall")
        self.assertEqual(self._run(f), 4)
        self.assertEqual(self.opened, ["c1", "c2"])  # 3 つ目は開かない
        self.assertEqual(g.read_stop()["kind"], "login_redirect")
        self.assertEqual(self._row()["guard"], "login_redirect")

    def test_one_wall_then_recovered_no_trip(self):
        def f(page, cl):
            if cl["cluster_id"] == "c1":
                raise m.LoginWallError("wall")
            return [{"url": "u"}]
        self.assertEqual(self._run(f), 0)
        self.assertIsNone(g.read_stop())

    def test_danger_exit4(self):
        def f(page, cl):
            g.trip("captcha", "t")
            raise g.XAccountDanger("captcha", "https://x.com/i/flow/consent")
        self.assertEqual(self._run(f), 4)
        self.assertEqual(self.opened, ["c1"])
        self.assertEqual(self._row()["guard"], "captcha")

    def test_stop_file_skips(self):
        g.trip("lock", "t")
        self.assertEqual(self._run(lambda p, c: []), 5)
        self.assertEqual(self._row()["status"], "skipped")
        self.assertEqual(self.opened, [])


if __name__ == "__main__":
    unittest.main()
