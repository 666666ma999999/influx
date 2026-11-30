#!/usr/bin/env python3
"""非公開リスト 2 本（「信頼」「投資」）を読む（P-ENV-335 案 2・2026-11-29 新設）.

人を 1 人ずつ開く代わりに、X の非公開リスト（自分だけが見える人のまとめ）を 1 回開いて下へ送る。
  - 信頼（記事ネタ・用途 2）: 前の前の回の頭の投稿まで読み直す＝同じ投稿を 2 回見て、2 回の間のいいねの増えで並べられる
  - 投資（投資の兆し・用途 5）: 前の回の頭の投稿まで読む。銘柄の印（4 桁の番号か $記号）と理由の語の両方がある投稿を別に出す
読み直しの所まで届かず上限（max_scrolls）で止めたら「上限で切れた」に数える。初めての回は届く所が無いので上限まで読む。

守ること:
  - 隠す指定（--disable-blink-features=AutomationControlled）も名乗りの上書きも初めから付けない（企画 §9「新しく足す便は初めから隠す指定を付けない」）
  - list_id が未設定（人の追加はオーナーの手）の間は X を開かず、skipped の 1 行だけ書いて終了 0
  - 守りの札があれば X を開かずに終了 5。警告・ロック・本人確認・CAPTCHA の画面は札を書いて終了 4
  - 人が足されるまでの空のリストでも落ちない（結果なしの印を見たら「本当に 0 件」）

終了コード: 0＝読めた（上限で切れた時・途中で描画の部分が落ちた時も、読めた分があれば 0・記録は partial）／1＝読めなかった／4＝札を書いて止めた／5＝札があって何もしなかった
出力: output/x_lists/<name>/list-YYYY-MM-DD.jsonl（1 投稿×1 回＝1 行）・signals-YYYY-MM-DD.jsonl（投資だけ）・state.json（過去の回の頭と尻の番号）
実行: docker exec xstock-vnc python3 /app/scripts/x_list_reader.py --list shinrai
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from x_watchlist_tracer import parse_article, load_cookies_or_raise  # noqa: E402  投稿カードの読み方は 30 人の見回りと同じ
from bookmarks_keyword_digest_collect_browser import is_login_wall_url  # noqa: E402
from collector import x_account_guard as guard  # noqa: E402
from collector.x_run_record import RunRecord  # noqa: E402

APP = Path("/app") if Path("/app/scripts").exists() else Path(__file__).resolve().parent.parent
CONFIG = APP / "configs" / "x_lists.json"
OUT_ROOT = APP / "output" / "x_lists"
PROFILE = APP / "x_profiles" / "maaaki"
SCRIPT = "x_list_reader"
EXIT_FAIL = 1
EXIT_WALL = 4
KEEP_RUNS = 6

_TICKER_JP = re.compile(r"(?<![\d.,０-９])[1-9]\d{3}(?![\d年月日円万億件%％.,０-９])")
_TICKER_US = re.compile(r"\$[A-Z]{1,5}\b")


class _LoginWall(Exception):
    """リストの画面がログイン画面へ転送された."""


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def load_config(path: Optional[Path] = None) -> dict:
    return json.loads((path or CONFIG).read_text(encoding="utf-8"))


def get_list(cfg: dict, name: str) -> dict:
    for L in cfg.get("lists", []):
        if L.get("name") == name:
            return L
    raise SystemExit(f"configs/x_lists.json に {name!r} が無い")


def state_path(name: str) -> Path:
    return OUT_ROOT / name / "state.json"


def load_state(name: str) -> dict:
    p = state_path(name)
    if not p.exists():
        return {"runs": []}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d.get("runs"), list) else {"runs": []}
    except (OSError, ValueError):
        return {"runs": []}


def save_state(name: str, state: dict) -> None:
    p = state_path(name)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def stop_id_for(state: dict, read_back: int) -> Optional[int]:
    """読み直しの所（この番号以下の投稿が出たら届いた）。read_back=2 は前の前の回の頭・1 は前の回の頭.

    前の回が read_back 回に満たない時は、残っている一番古い回の頭まで。初めての回は None（上限まで読む）。
    その後の回に、目指した所へ届かずに終えた回（incomplete・上限で切れた・途中で落ちた）があれば、
    その回が目指した所（aim_id）まで戻る＝抜けた区間を次の回で取り戻す（2026-11-30 Codex 読み直し）。
    """
    runs = [r for r in state.get("runs", []) if r.get("head_id")]
    if not runs:
        return None
    i = len(runs) - read_back if len(runs) >= read_back else 0
    stop = int(runs[i]["head_id"])
    for r in runs[i:]:
        if r.get("incomplete") and r.get("aim_id"):
            stop = min(stop, int(r["aim_id"]))
    return stop


def has_ticker(text: str) -> bool:
    return bool(_TICKER_JP.search(text or "") or _TICKER_US.search(text or ""))


def extract_signals(rows: List[dict], reason_words: List[str]) -> List[dict]:
    """銘柄の印と理由の語の両方がある投稿だけ（投資の兆し）."""
    out = []
    for r in rows:
        text = r.get("text") or ""
        hits = [w for w in reason_words if w.lower() in text.lower()]
        if hits and has_ticker(text):
            out.append({**r, "reason_hits": hits,
                        "tickers": sorted(set(_TICKER_JP.findall(text) + _TICKER_US.findall(text)))})
    return out


def _empty_state_seen(page) -> bool:
    for sel in ('[data-testid="empty_state_header_text"]', '[data-testid="emptyState"]'):
        try:
            if page.locator(sel).count():
                return True
        except Exception:  # noqa: BLE001
            pass
    return False


def read_list(page, list_id: str, stop_id: Optional[int], max_scrolls: int,
              stale_scrolls: int) -> Tuple[List[dict], Dict[str, Any]]:
    """リストを開いて、読み直しの所に届くか上限まで下へ送る."""
    info: Dict[str, Any] = {"reached": False, "scrolls": 0, "empty": False, "end_of_list": False, "crashed": False}
    page.goto(f"https://x.com/i/lists/{list_id}", wait_until="domcontentloaded", timeout=45_000)
    page.wait_for_timeout(2500)
    guard.check_page(page, SCRIPT)
    if is_login_wall_url(page.url):
        raise _LoginWall(page.url)
    try:
        page.wait_for_selector("article", timeout=20_000)
    except Exception:  # noqa: BLE001  投稿が出ない＝空のリストか読み込み失敗。印で分ける
        info["empty"] = _empty_state_seen(page)
        return [], info

    by_id: Dict[str, dict] = {}
    stale = 0
    while True:
        before = len(by_id)
        try:
            arts = page.locator("article").all()
        except Exception as e:  # noqa: BLE001
            if not _is_crash(e):
                raise
            info["crashed"] = True  # 描画の部分が落ちた＝そこまでに読んだ分を残して終える
            break
        for art in arts:
            try:
                card = parse_article(art)
            except Exception as e:  # noqa: BLE001
                if _is_crash(e):
                    info["crashed"] = True
                    break
                continue
            if card and card["tweet_id"] not in by_id:
                by_id[card["tweet_id"]] = card
        if info["crashed"]:
            break
        # 届いたかは「その人の投稿」だけで見る（リポストは古い番号が上に来るので 1 件で誤って届いたにしない・2026-11-29 Codex 読み直し）
        own = _own_ids(by_id.values())
        if stop_id is not None and own and min(own) <= stop_id:
            info["reached"] = True
            break
        if info["scrolls"] >= max_scrolls:
            break
        stale = stale + 1 if len(by_id) == before else 0
        if stale >= stale_scrolls:
            info["end_of_list"] = True  # これ以上出てこない＝リストの終わり
            break
        try:
            page.evaluate("window.scrollBy(0, window.innerHeight * 2)")
            info["scrolls"] += 1
            page.wait_for_timeout(1500)
        except Exception as e:  # noqa: BLE001
            if not _is_crash(e):
                raise
            info["crashed"] = True
            break
    return list(by_id.values()), info


_CRASH_MARKS = ("Target crashed", "Target page, context or browser has been closed")


def _is_crash(e: BaseException) -> bool:
    """ページ（描画の部分）が落ちた印。2026-11-30 の信頼の試しで、長く送ると約 1 分 40 秒で
    Page.evaluate: Target crashed になった（投資の 60 回は通った）。落ちても読んだ分は捨てない."""
    msg = str(e)
    return any(k in msg for k in _CRASH_MARKS)


def _own_ids(cards) -> List[int]:
    """リポスト・固定などの添え書き（social_context）が無い投稿の番号＝並びが時刻の順になっている物."""
    return [int(c["tweet_id"]) for c in cards if not (c.get("social_context") or "").strip()]


def _append_jsonl(path: Path, rows: List[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _seen_before(name: str, days: int = 3) -> set:
    """直近の回で見た番号（2 回目に見た投稿の数を記録に出す）."""
    ids: set = set()
    today = _dt.date.today()
    for i in range(days):
        p = OUT_ROOT / name / f"list-{today - _dt.timedelta(days=i)}.jsonl"
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                ids.add(json.loads(line)["tweet_id"])
            except (ValueError, KeyError, TypeError):
                continue
    return ids


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="非公開リスト（信頼・投資）を読む")
    ap.add_argument("--list", required=True, choices=["shinrai", "toushi"])
    ap.add_argument("--max-scrolls", type=int, default=None)
    args = ap.parse_args(argv)

    cfg = load_config()
    L = get_list(cfg, args.list)
    name = L["name"]
    rec = RunRecord(SCRIPT, youto=int(L["youto"]), michi="C", yotei=1, kind="atarashii", target=name)
    rec.install_atexit()
    guard.assert_not_stopped(SCRIPT, rec)

    if not L.get("list_id"):
        print(f"リスト「{L.get('label', name)}」の番号が未設定（configs/x_lists.json）。X を開かずに終わります")
        rec.skip("list_not_set")
        return rec.finish(0)

    state = load_state(name)
    stop_id = stop_id_for(state, int(L.get("read_back", 1)))
    max_scrolls = args.max_scrolls if args.max_scrolls is not None else int(L.get("max_scrolls", 60))
    cookies = load_cookies_or_raise(PROFILE / "cookies.json")
    run_id = uuid.uuid4().hex[:12]

    from playwright.sync_api import sync_playwright  # 試しで偽物に差し替えられるように中で読む

    code = EXIT_FAIL
    with sync_playwright() as p:
        # 隠す指定・名乗りの上書きは付けない（新しく足す便は初めから付けない）
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context()
            context.add_cookies(cookies)
            page = context.new_page()
            code = _read_and_record(page, L, name, cfg, rec, state, stop_id, max_scrolls, run_id)
        finally:
            # 保存と 1 行の記録は済んでいる＝落ちた後の後始末で固まっても（外の時間の上限で止められても）読んだ分は残る
            try:
                browser.close()
            except Exception as e:  # noqa: BLE001
                print(f"ブラウザの後始末で誤り（記録は済み）: {type(e).__name__}: {e}", file=sys.stderr)
    return code


def _read_and_record(page, L: dict, name: str, cfg: dict, rec: RunRecord, state: dict,
                     stop_id: Optional[int], max_scrolls: int, run_id: str) -> int:
    """リストを読み、投稿・兆し・止まる所・1 行の記録まで書いて終了コードを返す（ブラウザを閉じる前に呼ぶ）."""
    rows: List[dict] = []
    info: Dict[str, Any] = {}
    try:
        rows, info = read_list(page, str(L["list_id"]), stop_id, max_scrolls, int(L.get("stale_scrolls", 4)))
        guard.note_target(SCRIPT, name, False, page.url)
    except guard.XAccountDanger as e:
        print(f"X の警告の画面（{e.kind}）。@twittora_ の自動を止めました", file=sys.stderr)
        rec.guard = e.kind
        rec.fail(name, f"guard_{e.kind}")
    except _LoginWall as e:
        print(f"ログイン画面へ転送: {e}", file=sys.stderr)
        rec.fail(name, "login_wall")
        if guard.confirm_login_after_wall(page, SCRIPT, name, str(e), is_wall=is_login_wall_url):
            rec.guard = "login_redirect"
    except Exception as e:  # noqa: BLE001
        print(f"リストを読めなかった: {type(e).__name__}: {e}", file=sys.stderr)
        rec.fail(name, type(e).__name__)

    if rec.fails:
        return rec.finish(EXIT_WALL if rec.guard else EXIT_FAIL)

    seen = _seen_before(name)
    today = _dt.date.today()
    for r in rows:
        r.update({"list": name, "run_id": run_id, "seen_before": r["tweet_id"] in seen})
    _append_jsonl(OUT_ROOT / name / f"list-{today}.jsonl", rows)

    if info.get("crashed"):
        rec.add_cut("renderer_crash", 1)  # 途中で描画の部分が落ちた＝そこから先は読めていない
        print(f"リスト「{L.get('label', name)}」: 途中で描画の部分が落ちた（ページ送り {info.get('scrolls', 0)} 回・"
              f"読めた {len(rows)} 件は残す）", file=sys.stderr)
    if info.get("crashed") and not rows:
        rec.fail(name, "renderer_crash")
        return rec.finish(EXIT_FAIL)
    rec.ok(name, len(rows), zero_confirmed=(bool(info.get("empty")) if not rows else None))
    rec.add_pages(int(info.get("scrolls", 0)))
    if stop_id is not None and not info.get("reached") and not info.get("end_of_list"):
        rec.add_cut("list_not_reached", 1)
    rec.extra.update({"stop_id": str(stop_id) if stop_id else None, "reached": bool(info.get("reached")),
                      "crashed": bool(info.get("crashed")),
                      "first_run": stop_id is None, "end_of_list": bool(info.get("end_of_list")),
                      "seen_again": sum(1 for r in rows if r["seen_before"]), "run_id": run_id})

    if name == "toushi":
        sig = extract_signals(rows, cfg.get("toushi_signal", {}).get("reason_words", []))
        _append_jsonl(OUT_ROOT / name / f"signals-{today}.jsonl", sig)
        rec.extra["signals"] = len(sig)

    ids = _own_ids(rows)  # 次の回の止まる所も、その人の投稿の番号で持つ
    if ids:
        run = {"started_at": rec.started.isoformat(timespec="seconds"), "run_id": run_id,
               "head_id": str(max(ids)), "last_id": str(min(ids)), "n": len(rows)}
        if stop_id is not None and not info.get("reached") and not info.get("end_of_list"):
            # 目指した所へ届かずに終えた＝次の回はここまで戻る（stop_id_for）
            run.update({"incomplete": True, "aim_id": str(stop_id)})
        state["runs"] = (state.get("runs", []) + [run])[-KEEP_RUNS:]
        save_state(name, state)

    print(f"リスト「{L.get('label', name)}」: {len(rows)} 件・ページ送り {info.get('scrolls', 0)} 回・"
          f"読み直しの所 {'届いた' if info.get('reached') else ('初めての回' if stop_id is None else '届かず')}")
    return rec.finish(0)


if __name__ == "__main__":
    sys.exit(main())
