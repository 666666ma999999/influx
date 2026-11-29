"""AI日報の先頭の「X の集め・用途ごと」の行（x_youto_report.py）の試し（P-ENV-335・2026-11-29）.

  記録を始めた後の予定の回に 1 行が無い → 🔴 動かなかった便
  記録を始める前の回 → 数えない
  一部の失敗・上限で切れた → 🟡
  人ごとに続けて失敗 3 回で黄・7 回で赤・色が変わった時だけ知らせる
  週 1 のリサーチのログの止まった日・pokeca の [x] done 行・夜の便の「既に実行中」
  相場の 1 日だけの跳びを「兆しではなく候補」で出す
  札・合鍵の日数・隠す指定を外した便の回数
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

import x_youto_report as m  # noqa: E402
from collector import x_account_guard as g  # noqa: E402

NOW = datetime(2026, 12, 2, 8, 0, tzinfo=m.JST)  # 水曜の朝


def _row(script, start, status="run", youto=2, **kw):
    r = {"script": script, "started_at": start.isoformat(), "date": start.strftime("%Y-%m-%d"),
         "status": status, "youto": youto, "uteta": 1, "toreta": 5, "honto_zero": 0, "fumei_zero": 0,
         "cut_total": 0, "fails": 0, "failed_targets": [], "ok_targets": []}
    r.update(kw)
    return r


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.d = d
        self.rw = d / "rw.log"
        self.err = d / "pokeca.err"
        self.night = d / "night.err"
        self.sched = {"youto_names": {"2": "記事ネタ", "3": "客の声", "4": "相場の兆し", "5": "投資の兆し"},
                      "furi_hazushi": {"order": [{"id": "A4", "script": "fetch_bookmarks", "need_runs": 7,
                                                  "since": "2026-11-29"}]},
                      "jobs": [
                          {"job": "com.masa.bookmarks-daily", "youto": 2, "name": "ブックマーク",
                           "times": [{"hour": 7, "minute": 25}], "grace_min": 30, "evidence": "run_log",
                           "scripts": ["fetch_bookmarks"]},
                          {"job": "com.masa.xbuzz-tracer", "youto": 2, "name": "30 人の見回り",
                           "times": [{"hour": 13, "minute": 47}], "grace_min": 60, "evidence": "run_log",
                           "scripts": ["x_watchlist_tracer"]},
                          {"job": "com.masa.pokeca-x-2h", "youto": 3, "name": "客の声", "interval_sec": 7200,
                           "per_day": 12, "evidence": "pokeca_err", "log": str(self.err)},
                          {"job": "com.masa.night", "youto": 3, "name": "夜の回", "times": [{"hour": 23, "minute": 30}],
                           "evidence": "pokeca_night", "log": str(self.night)},
                          {"job": "com.influx.research-weekly", "youto": 5, "name": "週 1 のリサーチ",
                           "times": [{"weekday": 6, "hour": 9, "minute": 0}], "grace_min": 720,
                           "evidence": "research_log", "log": str(self.rw)},
                          {"job": "x-list-toushi", "youto": 5, "registered": False, "times": [],
                           "evidence": "run_log", "scripts": ["x_list_reader"]},
                      ]}
        self.watch = d / "watch_log.jsonl"
        self.cookies = d / "cookies.json"
        self.cookies.write_text("{}")
        old = (NOW - timedelta(days=12)).timestamp()
        os.utime(self.cookies, (old, old))
        self.patches = [
            mock.patch.dict(os.environ, {"X_GUARD_DIR": str(d / "guard"), "X_RUN_LOG": str(d / "run_log.jsonl")}),
            mock.patch.object(m, "WATCH_LOG", self.watch),
            mock.patch.object(m, "COOKIES", self.cookies),
            mock.patch.object(m, "_price_labels", lambda: {"gen1-hdd": "HDD 値段"}),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def _build(self, rows):
        return m.build(NOW, self.sched, rows)

    def test_missed_after_record_start_is_red(self):
        rows = [_row("x_watchlist_tracer", NOW - timedelta(days=2))]  # 記録は 2 日前から
        lines, colors = self._build(rows)
        line = next(x for x in lines if "記事ネタ" in x)
        self.assertTrue(line.startswith("- 🔴"))
        self.assertIn("ブックマーク 12/2 07:25", line)
        self.assertIn("30 人の見回り 12/1 13:47", line)

    def test_before_record_start_not_counted(self):
        rows = [_row("fetch_bookmarks", NOW - timedelta(minutes=30))]  # 記録は今朝から
        lines, _ = self._build(rows)
        line = next(x for x in lines if "記事ネタ" in x)
        self.assertIn("動かなかった便 0", line)
        self.assertTrue(line.startswith("- 🟢"))

    def test_partial_is_yellow_with_failed_names(self):
        rows = [_row("fetch_bookmarks", NOW - timedelta(minutes=30), status="partial", fails=1,
                     failed_targets=["bookmarks"], cut_total=3)]
        line = next(x for x in self._build(rows)[0] if "記事ネタ" in x)
        self.assertTrue(line.startswith("- 🟡"))
        self.assertIn("失敗 1（bookmarks）", line)
        self.assertIn("上限で切れた 3", line)

    def test_streak_colors_and_change(self):
        base = NOW - timedelta(days=9)
        rows = [_row("x_watchlist_tracer", base + timedelta(hours=i), status="partial",
                     failed_targets=["1stegon_ai"], ok_targets=["a"]) for i in range(7)]
        lines, colors = self._build(rows)
        self.assertEqual(colors["streak:x_watchlist_tracer:1stegon_ai"], "red")
        self.assertTrue(any("続けて失敗" in x and "🔴1stegon_ai 7 回" in x for x in lines))
        ch = m.changed_colors({"streak:x_watchlist_tracer:1stegon_ai": "yellow"}, colors)
        self.assertEqual(ch, [("streak:x_watchlist_tracer:1stegon_ai", "yellow", "red")])
        self.assertEqual(m.changed_colors({"streak:x_watchlist_tracer:1stegon_ai": "red"}, colors), [])
        rows.append(_row("x_watchlist_tracer", base + timedelta(hours=8), ok_targets=["1stegon_ai"]))
        self.assertNotIn("streak:x_watchlist_tracer:1stegon_ai", self._build(rows)[1])

    def test_pokeca_and_night(self):
        t = NOW - timedelta(hours=3)
        self.err.write_text("".join(
            f"[{(t - timedelta(hours=2 * i)).strftime('%Y-%m-%d %H:%M:%S')}] [x] done: queries=53 candidates=9 fetched=200 seenTotal=1\n"
            for i in range(10)))
        self.night.write_text("既に実行中のようです（x/.run-night.lock）。二重起動は出力の競合になるので中止します。\n")
        mt = (NOW - timedelta(hours=8)).timestamp()
        os.utime(self.night, (mt, mt))
        lines, _ = self._build([])
        line = next(x for x in lines if "客の声" in x and x.startswith("- "))
        self.assertTrue(line.startswith("- 🔴"))
        self.assertIn("取れた 2000 件", line)
        self.assertIn("客の声 1 回足りない", line)
        self.assertTrue(any("既に実行中" in x for x in lines))

    def test_research_weekly_stop(self):
        self.rw.write_text("=== Phase 2: Collect ===\n週次リサーチ完了: - 2026-11-21 09:30 JST: x\n"
                           "=== Phase 2: Collect ===\n週次リサーチ完了: - 2026-11-28 11:59 JST: x\n"
                           "FATAL: 週次停止: 抽出結果 JSON が不正（生出力: ~/x.txt）\n")
        lines, _ = self._build([])
        inv = next(x for x in lines if "投資の兆し" in x)
        self.assertTrue(inv.startswith("- 🟡"))
        self.assertTrue(any("2026-11-28 の回で止まった（抽出結果 JSON が不正）" in x and "2026-11-21" in x for x in lines))

    def test_research_weekly_split_runs(self):
        # Phase 2 より前で止まった回（Docker の起動失敗）を前の回にくっつけない（2026-11-29 Codex 読み直し）
        self.rw.write_text("=== Phase 2: Collect ===\n週次リサーチ完了: - 2026-11-21 09:30 JST: x\n"
                           "警告: 合鍵\nFATAL: 週次停止: Docker 起動失敗\n")
        st = m.research_weekly_state(self.rw)
        self.assertEqual(st["last_ok"], "2026-11-21")
        self.assertEqual(st["last"]["fatal"], "FATAL: 週次停止: Docker 起動失敗")
        # 完了の行の後に FATAL が出た回は通った回に数えない・次の回の Phase 2 より前の行は次の回の頭
        self.rw.write_text("=== Phase 2: Collect ===\n週次リサーチ完了: - 2026-11-21 09:30 JST: x\n"
                           "FATAL: 週次停止: 抽出結果 JSON が不正\n"
                           'time="2026-11-28T09:00:01+09:00" x\n=== Phase 2: Collect ===\n')
        st = m.research_weekly_state(self.rw)
        self.assertIsNone(st["last_ok"])
        self.assertEqual(st["last"]["date"], "2026-11-28")
        self.assertIsNone(st["last"]["fatal"])

    def test_research_weekly_missed_saturday(self):
        self.rw.write_text("=== Phase 2: Collect ===\n週次リサーチ完了: - 2026-11-21 09:30 JST: x\n")
        inv = next(x for x in self._build([])[0] if "投資の兆し" in x)
        self.assertIn("週 1 のリサーチ 11/28", inv)

    def test_price_candidates(self):
        self.watch.write_text(json.dumps({"date": "2026-12-01", "query_id": "gen1-hdd", "count": 57, "z": 5.49}) + "\n")
        lines, _ = self._build([])
        self.assertTrue(any("兆しではなく候補" in x and "「HDD 値段」57 件（z 5.49）" in x for x in lines))

    def test_guard_line(self):
        rows = [_row("fetch_bookmarks", NOW - timedelta(days=1, minutes=30)),
                _row("fetch_bookmarks", NOW - timedelta(minutes=30), status="failed")]
        g.trip("lock", "x_watchlist_tracer", "https://x.com/account/access")
        last = self._build(rows)[0][-1]
        self.assertIn("守りの札あり（ロックの画面", last)
        self.assertIn("合鍵を入れてから 12 日", last)
        self.assertIn("A4 1/7 回", last)

    def test_unregistered_jobs_not_expected(self):
        lines, _ = self._build([_row("fetch_bookmarks", NOW - timedelta(minutes=30))])
        inv = next(x for x in lines if "投資の兆し" in x)
        self.assertIn("（便 1）", inv)

    @unittest.skipUnless(sys.platform == "darwin", "plutil は macOS だけ")
    def test_check_schedule(self):
        agents = self.d / "agents"
        agents.mkdir()
        (agents / "com.masa.bookmarks-daily.plist").write_text(
            '<?xml version="1.0"?><plist version="1.0"><dict><key>StartCalendarInterval</key>'
            '<dict><key>Hour</key><integer>7</integer><key>Minute</key><integer>30</integer></dict></dict></plist>')
        bad = m.check_schedule({"jobs": [self.sched["jobs"][0]]}, agents)
        self.assertEqual(len(bad), 1)
        self.assertIn("時刻", bad[0])


if __name__ == "__main__":
    unittest.main()
