#!/usr/bin/env python3
"""ライブ・バズトレーサー — ウォッチリストの X アカウントを巡回し、投稿の伸びを時系列で追う。

背景（2026-07-21 新設・x-buzz 役割監査の裁定1）:
  週次収集（x_search_collect_twittora.py）は「上がりきったバズの写真」しか撮れない。
  本装置は注目アカウント10-15を高頻度で見回り、同一投稿を巡回毎に再計測して
  「今まさに伸び始めている投稿」を速度（likes/時）で検知する＝バズの"動画"を撮る。

役割分担:
  - 収集器（週次・面・コーパス用）は残す。本装置は別レーン（ライブ・ウォッチリスト）
  - official レーンの新投稿検知は速報通知（裁定7）の入力になる（通知の配線は launchd 側）

出力:
  - output/x_tracer/tracer-YYYY-MM-DD.jsonl  … スナップショット行（1投稿×1巡回=1行）
  - output/x_tracer/alerts-YYYY-MM-DD.jsonl  … 検知行（rising / official_new）

実行場所: influx xstock-vnc コンテナ内（fetch_followers.py と同じ・headless）。
  docker exec xstock-vnc python3 /app/scripts/x_watchlist_tracer.py
"""
from __future__ import annotations

import datetime as _dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tier3_posting.shared.cookie_crypto import load_cookies_or_raise  # noqa: E402
from x_search_collect_twittora import parse_aria_metrics  # noqa: E402  # aria正確指標を再利用
from bookmarks_keyword_digest_collect_browser import is_login_wall_url  # noqa: E402
from collector import x_account_guard as guard  # noqa: E402  # @twittora_ を守る止め（P-ENV-335 §9）
from collector.x_run_record import RunRecord  # noqa: E402  # 全部の便の 1 行の記録（P-ENV-335 §6）

from playwright.sync_api import sync_playwright  # noqa: E402

APP = Path("/app") if Path("/app/scripts").exists() else Path(__file__).resolve().parent.parent
CONFIG = APP / "configs" / "x_watchlist.json"
OUT_DIR = APP / "output" / "x_tracer"
PROFILE = "/app/x_profiles/maaaki"
SCRIPT = "x_watchlist_tracer"
# 終了コード（2026-11-29 P-ENV-335 監査 ②-2）: 0=全員取れた／1=全員 0 件（包みが 1 回だけ打ち直す）／
# 3=一部の人が失敗（打ち直さない・人ごとに続けて失敗した回数は AI日報が数える）／4=ログイン壁・警告の画面／5=守りの札
EXIT_PARTIAL = 3
EXIT_WALL = 4


class _LoginWall(Exception):
    pass

_STATUS_RE = re.compile(r"/([A-Za-z0-9_]+)/status/(\d+)")


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def load_config() -> dict:
    return json.loads(CONFIG.read_text())


def load_recent_snapshots(days: int = 3) -> dict:
    """直近 days 日のスナップショットを tweet_id → [rows(時刻昇順)] で返す。"""
    by_id: dict[str, list[dict]] = {}
    today = _dt.date.today()
    for i in range(days, -1, -1):
        f = OUT_DIR / f"tracer-{today - _dt.timedelta(days=i)}.jsonl"
        if not f.exists():
            continue
        for line in f.read_text().splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            # dict 以外・必須キー欠落は履歴に採用しない (2026-07-21 Codex R1 W1)
            if not isinstance(row, dict) or not row.get("tweet_id") or not row.get("scraped_at"):
                continue
            by_id.setdefault(row["tweet_id"], []).append(row)
    return by_id


def scrape_profile(page, handle: str, max_posts: int) -> list[dict]:
    """プロフィールタイムライン先頭の投稿を最大 max_posts 件取得。fail-soft。"""
    rows: list[dict] = []
    page.goto(f"https://x.com/{handle}", wait_until="domcontentloaded", timeout=45_000)
    guard.check_page(page, SCRIPT)  # 警告・ロック・本人確認・CAPTCHA なら札を書いて XAccountDanger
    if is_login_wall_url(page.url):
        raise _LoginWall(page.url)
    page.wait_for_selector("article", timeout=25_000)
    page.wait_for_timeout(1500)
    for art in page.locator("article").all()[: max_posts + 4]:  # pinned/RT ぶん余分に見る
        try:
            card = parse_article(art)
        except Exception:
            continue
        if not card:
            continue
        rows.append({
            "tweet_id": card["tweet_id"],
            "handle": handle,
            "author": card["author"],
            "url": card["url"],
            "posted_at": card["posted_at"],
            "text": card["text"],
            "text_truncated": card["text_truncated"],
            # 他人の投稿の再掲は追跡対象外
            "is_repost": card["author"].lower() != handle.lower(),
            "social_context": card["social_context"],
            **card["metrics"],
            "scraped_at": card["scraped_at"],
        })
        if len([r for r in rows if not r["is_repost"]]) >= max_posts:
            break
    return rows


def parse_article(art) -> dict | None:
    """投稿のカード 1 枚（article）を読む。番号が取れなければ None.

    30 人の見回りと非公開リストの読み（x_list_reader.py）が同じ読み方を使う（2026-11-29 切り出し）。
    """
    link = art.locator('a[href*="/status/"]').first
    m = _STATUS_RE.search(link.get_attribute("href") or "")
    if not m:
        return None
    author, tweet_id = m.group(1), m.group(2)
    # socialContext = 「リポスト」「固定」等のバッジ
    ctx = ""
    sc = art.locator('[data-testid="socialContext"]')
    if sc.count():
        ctx = (sc.first.inner_text() or "").strip()
    posted_at = None
    t = art.locator("time").first
    if t.count():
        posted_at = t.get_attribute("datetime")
    text = ""
    # 長い投稿は一覧の画面で途中までしか出ない（「さらに表示」の印がある）。
    # 印を記録し、後で投稿の画面を開いて全文に差し替える（fill_full_text・2026-11-19）
    truncated = art.locator('[data-testid="tweet-text-show-more-link"]').count() > 0
    tt = art.locator('[data-testid="tweetText"]')
    if tt.count():
        # U+2028/U+2029 は json.dumps が素通しし splitlines() を割る → 無害化
        text = tt.first.inner_text().replace("\u2028", " ").replace("\u2029", " ")
    aria = None
    grp = art.locator('[role="group"]').last
    if grp.count():
        aria = grp.get_attribute("aria-label")
    return {
        "tweet_id": tweet_id,
        "author": author,
        "url": f"https://x.com/{author}/status/{tweet_id}",
        "posted_at": posted_at,
        "text": text or "",
        "text_truncated": truncated,
        "social_context": ctx[:40],
        "metrics": parse_aria_metrics(aria),
        "scraped_at": now_iso(),
    }


def fill_full_text(page, rows: list[dict], history: dict, budget: list[int]) -> None:
    """一覧で途中までしか出ていない投稿の全文を、投稿の画面を開いて取り直す。

    2026-11-19 実害: @kenn の 237 字の投稿が一覧の画面の 149 字で記録され、AI日報が
    「全文を読んだ」として後半の結論（UI はデザインの語彙がボトルネック）を落とした提案を作った。
    syndication API も長い投稿は 149 字＋note_tweet の id しか返さないので、画面を開くしかない。
    - 前の巡回で全文が取れていれば、その文を使い回す（同じ投稿を毎回開かない）
    - 開くのは 1 回の巡回で budget[0] 件まで。取れなかった行は text_truncated=True のまま残す
    """
    for r in rows:
        if not r.get("text_truncated") or r.get("is_repost"):
            continue
        prev_full = next((h["text"] for h in reversed(history.get(r["tweet_id"]) or [])
                          if h.get("text_full") and h.get("text")), None)
        if prev_full:
            r.update(text=prev_full, text_truncated=False, text_full=True)
            continue
        if budget[0] <= 0:
            continue
        budget[0] -= 1
        try:
            page.goto(r["url"], wait_until="domcontentloaded", timeout=45_000)
            page.wait_for_selector('article [data-testid="tweetText"]', timeout=25_000)
            page.wait_for_timeout(1000)
            # 返信は投稿の画面の上に元の投稿が出るので、この投稿の番号へのリンク（日時）を持つ記事を選ぶ
            arts = page.locator("article").filter(
                has=page.locator(f'a[href*="/status/{r["tweet_id"]}"] time'))
            art = arts.first if arts.count() else page.locator("article").first
            full = art.locator('[data-testid="tweetText"]').first.inner_text()
            full = (full or "").replace("\u2028", " ").replace("\u2029", " ")
            if len(full) > len(r.get("text") or ""):
                r.update(text=full, text_truncated=False, text_full=True)
        except Exception as e:  # 1 件の失敗で巡回を止めない（印は残る）
            print(f"[{r['handle']}] 全文の取り直し失敗 {r['tweet_id']}: {type(e).__name__}", file=sys.stderr)


def detect(rows: list[dict], history: dict, cfg: dict, lane: str) -> list[dict]:
    """rising（速度超過）と official_new（公式の新投稿）を検知する。"""
    alerts: list[dict] = []
    thr = cfg.get("rising_likes_per_hour_ja", 15) if lane == "ja" else cfg.get("rising_likes_per_hour", 30)
    new_win_h = cfg.get("official_new_within_hours", 24)
    now = _dt.datetime.now(_dt.timezone.utc)
    for r in rows:
        if r["is_repost"]:
            continue
        prev = history.get(r["tweet_id"]) or []
        # official_new: 履歴に無い＋投稿が新しい
        if lane == "official" and not prev and r.get("posted_at"):
            try:
                age_h = (now - _dt.datetime.fromisoformat(r["posted_at"].replace("Z", "+00:00"))).total_seconds() / 3600
            except ValueError:
                age_h = None
            if age_h is not None and 0 <= age_h <= new_win_h:  # 未来時刻は時計ずれ (Codex R1 W2)
                alerts.append({"reason": "official_new", "age_hours": round(age_h, 1), **_alert_base(r)})
                continue
        # rising: 前回スナップショットとの差分速度
        if prev:
            last = prev[-1]
            try:
                dt_h = (
                    _dt.datetime.fromisoformat(r["scraped_at"]) - _dt.datetime.fromisoformat(last["scraped_at"])
                ).total_seconds() / 3600
            except (ValueError, TypeError):
                continue
            if dt_h < 0.25:  # 15分未満の再計測は速度ノイズ
                continue
            try:
                dl = (r.get("likes") or 0) - (last.get("likes") or 0)
            except TypeError:
                continue  # 数値でない likes は速度計算に使わない (Codex R1 W1)
            lph = dl / dt_h
            if lph >= thr:
                alerts.append({"reason": "rising", "likes_per_hour": round(lph, 1), **_alert_base(r)})
    return alerts


def _alert_base(r: dict) -> dict:
    return {
        "tweet_id": r["tweet_id"], "handle": r["handle"], "url": r["url"],
        "likes": r.get("likes"), "views": r.get("impressions"),
        "text_head": (r.get("text") or "")[:80], "detected_at": now_iso(),
    }


def main() -> int:
    cfg = load_config()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    today = _dt.date.today()
    snap_f = OUT_DIR / f"tracer-{today}.jsonl"
    alert_f = OUT_DIR / f"alerts-{today}.jsonl"

    rec = RunRecord(SCRIPT, youto=2, michi="C", yotei=len(cfg["handles"]))
    rec.install_atexit()
    guard.assert_not_stopped(SCRIPT, rec)
    history = load_recent_snapshots()
    cookies = load_cookies_or_raise(Path(PROFILE) / "cookies.json")
    stopped = None

    all_rows: list[dict] = []
    all_alerts: list[dict] = []
    failed: list[str] = []
    budget = [cfg.get("max_full_text_fetch", 15)]
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()
        context.add_cookies(cookies)
        page = context.new_page()
        for h in cfg["handles"]:
            handle, lane = h["handle"], h.get("lane", "en")
            try:
                rows = scrape_profile(page, handle, cfg.get("max_posts_per_handle", 10))
                guard.note_target(SCRIPT, handle, False)
                fill_full_text(page, rows, history, budget)
                own = [r for r in rows if not r["is_repost"]]
                all_alerts.extend(detect(rows, history, cfg, lane))
                all_rows.extend(rows)
                # 0 件の人は「不明」（プロフィールの画面に「投稿なし」の印を見ていない）
                rec.ok(handle, len(own), zero_confirmed=False)
                print(f"[{handle}] {len(own)}件（+repost {len(rows)-len(own)}）")
            except guard.XAccountDanger as e:
                failed.append(handle)
                rec.fail(handle, str(e))
                rec.guard = stopped = e.kind
                print(f"[{handle}] STOP: {e}", file=sys.stderr)
                break  # C の自動を全部止める（札は書いた）
            except _LoginWall as e:
                failed.append(handle)
                rec.fail(handle, "ログイン画面への転送")
                print(f"[{handle}] FAIL: ログイン画面への転送 {str(e)[:80]}", file=sys.stderr)
                if guard.note_target(SCRIPT, handle, True, str(e)):  # 続く人でも戻らない＝札を書いた
                    rec.guard = stopped = "login_redirect"
                    break
            except Exception as e:  # per-handle fail-soft
                failed.append(handle)
                rec.fail(handle, f"{type(e).__name__}: {str(e)[:80]}")
                print(f"[{handle}] FAIL: {type(e).__name__}: {str(e)[:80]}", file=sys.stderr)
        browser.close()

    with open(snap_f, "a", encoding="utf-8") as f:
        for r in all_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    if all_alerts:
        with open(alert_f, "a", encoding="utf-8") as f:
            for a in all_alerts:
                f.write(json.dumps(a, ensure_ascii=False) + "\n")

    n_series = sum(1 for r in all_rows if not r["is_repost"] and history.get(r["tweet_id"]))
    n_cut = sum(1 for r in all_rows if not r["is_repost"] and r.get("text_truncated"))
    print(f"--- 本文: 途中で切れたまま={n_cut}（全文に差し替え済みは text_full=True）")
    rec.add_cut("fulltext_budget", n_cut)  # 1 回の巡回で全文を開くのは max_full_text_fetch 件まで（監査 ②-4）
    rec.extra["metrics_missing_rows"] = sum(1 for r in all_rows if r.get("metrics_missing"))
    print(f"--- self-check: rows={len(all_rows)} 時系列2点目以降={n_series} "
          f"alerts={len(all_alerts)} failed_handles={failed or 'なし'}")
    # 全滅のみ失敗扱い（0件偽装の再発防止・grok収集の教訓）
    if stopped:
        return rec.finish(EXIT_WALL)
    if not all_rows:
        print("ERROR: 全ハンドル取得0件", file=sys.stderr)
        return rec.finish(1)
    if failed:
        # 一部の人の失敗も知らせる（2026-11-29 監査 ②-2: 1stegon_ai は 398 行すべて失敗でも知らせ無しだった）
        print(f"WARNING: {len(failed)} 人が失敗: {', '.join(failed)}", file=sys.stderr)
        return rec.finish(EXIT_PARTIAL)
    return rec.finish(0)


if __name__ == "__main__":
    sys.exit(main())
