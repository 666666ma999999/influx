"""発見器 collect_posts の「失敗した検索語を 1 回だけ取り直す」回帰テスト（2026-12-03・12-02 回 exit 3 の対応）。

通信なし: playwright・Cookie・collect_query をすり替える。待ち時間は 0 にすり替える。
実行: docker compose run --rm -v "$PWD/tests:/app/tests" -v "$PWD/scripts:/app/scripts" xstock python -m unittest tests.test_price_watch_discover_retry
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import price_watch_discover as d  # noqa: E402


def _run(fake_collect):
    pw = mock.MagicMock()
    with mock.patch.object(d.fetch_bookmarks, "load_cookies", return_value=[]), \
         mock.patch("playwright.sync_api.sync_playwright", return_value=mock.MagicMock(start=lambda: pw)), \
         mock.patch.object(d, "build_context_kwargs", return_value={}), \
         mock.patch.object(d.xs, "collect_query", side_effect=fake_collect), \
         mock.patch.object(d.xs, "LAST_QUERY", {"zero_confirmed": False, "hit_cap": False}, create=True), \
         mock.patch.object(d.time, "sleep"), \
         mock.patch.object(d, "REC", None):
        return d.collect_posts("2026-11-29")


class Retry(unittest.TestCase):
    def test_a_fail_once_then_ok(self):
        target = d.DISCOVER_QUERIES[1]
        calls = {}

        def f(page, q, *a, **k):
            calls[q] = calls.get(q, 0) + 1
            if q == target and calls[q] == 1:
                raise RuntimeError("boom-1")
            return []
        _, stats = _run(f)
        self.assertEqual(stats["errors"], [])
        self.assertIn(target, stats["per_query"])
        self.assertEqual(calls[target], 2)

    def test_b_fail_twice_keeps_error_with_message(self):
        target = d.DISCOVER_QUERIES[1]
        calls = {}

        def f(page, q, *a, **k):
            calls[q] = calls.get(q, 0) + 1
            if q == target:
                raise RuntimeError("boom-" + str(calls[q]))
            return []
        _, stats = _run(f)
        self.assertEqual(len(stats["errors"]), 1)
        self.assertIn("RuntimeError", stats["errors"][0])
        self.assertIn("boom", stats["errors"][0])
        self.assertNotIn(target, stats["per_query"])

    def test_c_retry_exactly_once_per_query(self):
        calls = {}

        def f(page, q, *a, **k):
            calls[q] = calls.get(q, 0) + 1
            raise RuntimeError("x")
        _, stats = _run(f)
        self.assertEqual(set(calls.values()), {2})
        self.assertEqual(len(stats["errors"]), len(d.DISCOVER_QUERIES))


if __name__ == "__main__":
    unittest.main()
