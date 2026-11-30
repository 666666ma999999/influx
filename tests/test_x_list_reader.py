"""非公開リストを読む台本（x_list_reader.py）の試し（P-ENV-335 案 2・2026-11-29）.

  番号が未設定 → X を開かず skipped・終了 0
  初めての回 → 上限まで読み、state に頭と尻の番号
  2 回目（信頼）→ 前の前の回の頭まで届いたら止める／届かず上限 → 上限で切れた（partial）
  空のリスト（結果なしの印）→ 本当に 0 件・落ちない
  警告の画面 → 終了 4・札
  投資 → 銘柄の印と理由の語の両方がある投稿だけ signals に
  起動に隠す指定を渡さない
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
        import tier3_posting.shared.cookie_crypto  # noqa: F401
    except ImportError:  # 試しの箱には無い＝合鍵を読む部品だけ偽物にする
        _cc = types.ModuleType("tier3_posting.shared.cookie_crypto")
        _cc.load_cookies_or_raise = lambda p: []
        for _n in ("tier3_posting", "tier3_posting.shared"):
            sys.modules.setdefault(_n, types.ModuleType(_n))
        sys.modules["tier3_posting.shared.cookie_crypto"] = _cc

try:
    import x_list_reader as m  # noqa: E402
    from collector import x_account_guard as g  # noqa: E402
    IMPORT_ERR = None
except Exception as exc:  # noqa: BLE001
    IMPORT_ERR = exc


class _Loc:
    def __init__(self, items=None, n=0):
        self._items = items or []
        self._n = n

    def all(self):
        return list(self._items)

    def count(self):
        return self._n


class _Page:
    """ids_pages: 下へ送るたびに見える投稿の番号（新しい順）."""

    def __init__(self, ids_pages, url_after="https://x.com/i/lists/1", empty=False, body=""):
        self.ids_pages = ids_pages
        self.pos = 0
        self.url = ""
        self.url_after = url_after
        self.empty = empty
        self.body = body
        self.frames = []

    def goto(self, url, **_kw):
        self.url = self.url_after if "lists" in url else url

    def wait_for_timeout(self, _ms):
        pass

    def wait_for_selector(self, _s, **_kw):
        if not self.ids_pages:
            raise TimeoutError("no article")

    def locator(self, sel):
        if "empty" in sel.lower():
            return _Loc(n=1 if self.empty else 0)
        if sel == "article":
            page = self.ids_pages[min(self.pos, len(self.ids_pages) - 1)] if self.ids_pages else []
            return _Loc(items=[{"id": i} for i in page], n=len(page))
        return _Loc()

    def evaluate(self, js):
        if "scrollBy" in js:
            self.pos += 1
            return None
        return self.body

    def title(self):
        return ""


class _CrashPage(_Page):
    """crash_after 回ページを送った後の送りで、描画の部分が落ちた時の誤りを出す."""

    def __init__(self, ids_pages, crash_after, crash_on_locator=False, message="Page.evaluate: Target crashed "):
        super().__init__(ids_pages)
        self.crash_after = crash_after
        self.crash_on_locator = crash_on_locator
        self.message = message

    def locator(self, sel):
        if self.crash_on_locator and sel == "article":
            raise RuntimeError("Locator.all: Target crashed ")
        return super().locator(sel)

    def evaluate(self, js):
        if "scrollBy" in js and self.pos >= self.crash_after:
            raise RuntimeError(self.message)
        return super().evaluate(js)


REPOSTS = {50}  # 古い投稿のリポスト（上の方に古い番号が出る）


def _card(art):
    i = art["id"]
    text = {"900": "7203 トヨタ 上方修正で決算が良い", "899": "今日は晴れ", "898": "$NVDA earnings beat"}.get(str(i), "x")
    ctx = "a reposted" if i in REPOSTS else ""
    return {"tweet_id": str(i), "author": "a", "url": f"https://x.com/a/status/{i}", "posted_at": None,
            "text": text, "text_truncated": False, "social_context": ctx, "metrics": {}, "scraped_at": "t"}


@unittest.skipIf(IMPORT_ERR is not None, f"依存が無い: {IMPORT_ERR}")
class ListReaderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.d = d
        self.log = d / "run_log.jsonl"
        self.cfg = {"lists": [
            {"name": "shinrai", "label": "信頼", "list_id": "111", "youto": 2, "read_back": 2,
             "max_scrolls": 3, "stale_scrolls": 2},
            {"name": "toushi", "label": "投資", "list_id": "222", "youto": 5, "read_back": 1,
             "max_scrolls": 3, "stale_scrolls": 2}],
            "toushi_signal": {"reason_words": ["決算", "上方修正", "earnings"]}}
        (d / "x_lists.json").write_text(json.dumps(self.cfg), encoding="utf-8")
        self.launch_args: list = []
        self.patches = [
            mock.patch.dict(os.environ, {"X_RUN_LOG": str(self.log), "X_GUARD_DIR": str(d / "guard")}),
            mock.patch.object(m, "CONFIG", d / "x_lists.json"),
            mock.patch.object(m, "OUT_ROOT", d / "out"),
            mock.patch.object(m, "load_cookies_or_raise", lambda p: []),
            mock.patch.object(m, "parse_article", _card),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def _row(self):
        return json.loads(self.log.read_text().splitlines()[-1])

    def _run(self, page, name="shinrai", close=None):
        ctx = types.SimpleNamespace(add_cookies=lambda c: None, new_page=lambda: page)

        def launch(**kw):
            self.launch_args.append(kw)
            return types.SimpleNamespace(new_context=lambda **k: ctx, close=close or (lambda: None))

        pw = types.SimpleNamespace(chromium=types.SimpleNamespace(launch=launch))

        @contextlib.contextmanager
        def sp():
            yield pw
        mod = types.ModuleType("playwright.sync_api")
        mod.sync_playwright = sp
        with mock.patch.dict(sys.modules, {"playwright.sync_api": mod}):
            try:
                return m.main(["--list", name])
            except SystemExit as e:
                return e.code

    def _set_list_id(self, name, value):
        for L in self.cfg["lists"]:
            if L["name"] == name:
                L["list_id"] = value
        (self.d / "x_lists.json").write_text(json.dumps(self.cfg), encoding="utf-8")

    def test_list_not_set_skips_without_browser(self):
        self._set_list_id("shinrai", None)
        self.assertEqual(self._run(_Page([[900]])), 0)
        row = self._row()
        self.assertEqual(row["status"], "skipped")
        self.assertEqual(row["skipped_reason"], "list_not_set")
        self.assertEqual(self.launch_args, [])

    def test_first_run_reads_to_cap_and_saves_state(self):
        page = _Page([[900, 899], [900, 899, 898], [898, 897], [897, 896]])
        self.assertEqual(self._run(page), 0)
        row = self._row()
        self.assertEqual(row["status"], "run")
        self.assertTrue(row["extra"]["first_run"])
        self.assertEqual(row["page_sends"], 3)
        st = json.loads((self.d / "out" / "shinrai" / "state.json").read_text())
        self.assertEqual(st["runs"][-1]["head_id"], "900")
        self.assertEqual(st["runs"][-1]["last_id"], "896")
        self.assertNotIn("AutomationControlled", json.dumps(self.launch_args))

    def test_second_prev_prev_head_reached(self):
        sp = self.d / "out" / "shinrai"
        sp.mkdir(parents=True)
        (sp / "state.json").write_text(json.dumps({"runs": [
            {"head_id": "898", "last_id": "800"}, {"head_id": "905", "last_id": "899"}]}))
        page = _Page([[910, 905], [905, 900], [899, 898], [897]])
        self.assertEqual(self._run(page), 0)
        row = self._row()
        self.assertTrue(row["extra"]["reached"])  # 前の前の回の頭 898 まで届いた
        self.assertEqual(row["extra"]["stop_id"], "898")
        self.assertEqual(row["status"], "run")

    def test_not_reached_is_cut(self):
        sp = self.d / "out" / "shinrai"
        sp.mkdir(parents=True)
        (sp / "state.json").write_text(json.dumps({"runs": [{"head_id": "100"}, {"head_id": "200"}]}))
        page = _Page([[910], [909], [908], [907], [906]])
        self.assertEqual(self._run(page), 0)
        row = self._row()
        self.assertEqual(row["cut"], {"list_not_reached": 1})
        self.assertEqual(row["status"], "partial")

    def test_old_repost_is_not_reached(self):
        # 古いリポスト 1 件で「届いた」と誤らない・止まる所もその人の投稿で持つ（2026-11-29 Codex 読み直し P1）
        sp = self.d / "out" / "shinrai"
        sp.mkdir(parents=True)
        (sp / "state.json").write_text(json.dumps({"runs": [{"head_id": "898"}, {"head_id": "905"}]}))
        page = _Page([[910, 50], [909], [908], [907], [906]])
        self.assertEqual(self._run(page), 0)
        row = self._row()
        self.assertFalse(row["extra"]["reached"])
        self.assertEqual(row["cut"], {"list_not_reached": 1})
        st = json.loads((sp / "state.json").read_text())
        self.assertEqual(st["runs"][-1]["last_id"], "907")

    def test_empty_list_true_zero(self):
        self.assertEqual(self._run(_Page([], empty=True)), 0)
        row = self._row()
        self.assertEqual(row["honto_zero"], 1)
        self.assertEqual(row["status"], "run")

    def test_lock_page_exit4(self):
        self.assertEqual(self._run(_Page([[900]], url_after="https://x.com/account/access")), 4)
        self.assertEqual(g.read_stop()["kind"], "lock")
        self.assertEqual(self._row()["guard"], "lock")

    def test_stop_file_exit5(self):
        g.trip("captcha", "t")
        self.assertEqual(self._run(_Page([[900]])), 5)
        self.assertEqual(self.launch_args, [])

    def test_renderer_crash_keeps_rows_partial(self):
        # 2026-11-30 実測: 信頼を長く送ると Page.evaluate: Target crashed。読めた分は残し、partial・終了 0
        page = _CrashPage([[900, 899], [898, 897], [896]], crash_after=2)
        self.assertEqual(self._run(page), 0)
        row = self._row()
        self.assertEqual(row["status"], "partial")
        self.assertEqual(row["cut"], {"renderer_crash": 1})
        self.assertTrue(row["extra"]["crashed"])
        self.assertEqual(row["toreta"], 5)  # 送り 2 回までに見えた 900〜896
        st = json.loads((self.d / "out" / "shinrai" / "state.json").read_text())
        self.assertEqual(st["runs"][-1]["head_id"], "900")

    def test_renderer_crash_before_any_row_fails(self):
        page = _CrashPage([[900]], crash_after=0, crash_on_locator=True)
        self.assertEqual(self._run(page), 1)
        row = self._row()
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["fail_reasons"], ["renderer_crash"])

    def test_other_error_is_not_crash(self):
        page = _CrashPage([[900]], crash_after=0, message="Page.evaluate: something else")
        self.assertEqual(self._run(page), 1)
        self.assertEqual(self._row()["status"], "failed")

    def test_record_written_before_browser_close(self):
        # 落ちた後の後始末で誤りが出ても、投稿と 1 行の記録は先に書かれている（2026-11-30 Codex 読み直し）
        def bad_close():
            self.assertTrue(self.log.exists() and self.log.read_text().strip(), "閉じる前に 1 行が無い")
            raise RuntimeError("Browser.close: Target page, context or browser has been closed")
        page = _CrashPage([[900, 899], [898]], crash_after=1)
        self.assertEqual(self._run(page, close=bad_close), 0)
        self.assertEqual(self._row()["cut"], {"renderer_crash": 1})
        self.assertEqual(len(list((self.d / "out" / "shinrai").glob("list-*.jsonl"))), 1)

    def test_incomplete_run_keeps_aim_for_next(self):
        # 届かずに終えた回の後は、その回が目指した所まで戻る＝抜けた区間を取り戻す（2026-11-30 Codex 読み直し）
        sp = self.d / "out" / "toushi"
        sp.mkdir(parents=True)
        (sp / "state.json").write_text(json.dumps({"runs": [{"head_id": "800", "last_id": "700"}]}))
        self.assertEqual(self._run(_Page([[910], [909], [908], [907], [906]]), "toushi"), 0)
        st = json.loads((sp / "state.json").read_text())
        self.assertTrue(st["runs"][-1]["incomplete"])
        self.assertEqual(st["runs"][-1]["aim_id"], "800")
        self.assertEqual(m.stop_id_for(st, 1), 800)  # 次の回も 800 まで（前の回の頭 910 では止めない）
        # 届いた回は incomplete を付けない
        self.assertEqual(self._run(_Page([[950, 920], [910, 850], [800]]), "toushi"), 0)
        st = json.loads((sp / "state.json").read_text())
        self.assertNotIn("incomplete", st["runs"][-1])
        self.assertEqual(m.stop_id_for(st, 1), 950)

    def test_toushi_signals(self):
        self.assertEqual(self._run(_Page([[900, 899, 898]]), "toushi"), 0)
        sig = (self.d / "out" / "toushi").glob("signals-*.jsonl")
        lines = [json.loads(x) for f in sig for x in f.read_text().splitlines()]
        self.assertEqual(sorted(x["tweet_id"] for x in lines), ["898", "900"])
        self.assertEqual(self._row()["youto"], 5)


class TickerTest(unittest.TestCase):
    @unittest.skipIf(IMPORT_ERR is not None, "依存が無い")
    def test_ticker_marks(self):
        self.assertTrue(m.has_ticker("7203 トヨタ"))
        self.assertTrue(m.has_ticker("$NVDA を買い"))
        self.assertFalse(m.has_ticker("2026年の決算"))
        self.assertFalse(m.has_ticker("1500円で受注"))


if __name__ == "__main__":
    unittest.main()
