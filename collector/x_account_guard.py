"""@twittora_（ログインした X＝道 C）を守る止め（P-ENV-335 企画 版 5.3 §9・§10・2026-11-29 案 2）.

決まり（企画 §9 の 1 行目・§10 の「全体」の行）:
  - X の警告・ロック・本人確認・CAPTCHA の画面が 1 回でも出たら、相場の毎晩の 55 語も含めて C の自動を全部止める。
  - ログイン画面への転送は、同じ便の続く口座（次の語・次の人）でも戻らない時に止める
    （1 口座だけの転送で、後で戻ったなら止めない＝influx の作業記録 research_weekly の 11-22 の直しと同じ考え）。
  - 再開は人が決める。AI は止めの札を外さない（外すのはオーナーが `python3 scripts/x_guard.py --resume` を打った時）。

止めの札: data/x_guard/STOP.json（ホストとコンテナの両方から見える data/ の下）。
C の台本は始めに assert_not_stopped() を呼び、札があれば何もせずに終わる（終了コード 5・記録は skipped）。

画面の見分け（誤って止めないための狭い見方）:
  - URL に決まった印（/account/access・/account/suspended・captcha・arkose・challenge・/i/flow/consent）がある
  - または、投稿のカードが 1 枚も無い画面で、題か本文の頭に決まった文（ロック・凍結・本人確認・CAPTCHA）がある
  （投稿の本文の「凍結」などで止めないよう、投稿のカードがある画面の本文は見ない）

標準ライブラリだけ・Python 3.9 とコンテナの両方で動く。playwright の page は持っている物だけを触る（無くても落ちない）。
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

JST = timezone(timedelta(hours=9))
EXIT_GUARD_STOPPED = 5   # 札があって何もしなかった便の終了コード（ほかの失敗の 1・壁の 1 と分ける）

DANGER_URL_MARKERS = (
    ("/account/access", "lock"),          # ロック・本人確認の画面（X の「アカウントへのアクセス」）
    ("/account/suspended", "suspended"),
    ("/account/login_challenge", "verify"),
    ("captcha", "captcha"),
    ("arkose", "captcha"),
    ("/i/flow/consent", "warning"),
)
DANGER_TEXT_MARKERS = (
    ("アカウントはロックされています", "lock"),
    ("アカウントがロックされました", "lock"),
    ("Your account has been locked", "lock"),
    ("Your account is locked", "lock"),
    ("アカウントは凍結されています", "suspended"),
    ("Your account is suspended", "suspended"),
    ("本人確認が必要", "verify"),
    ("本人であることを確認", "verify"),
    ("Verify your identity", "verify"),
    ("Confirm your identity", "verify"),
    ("人間であることを確認", "captcha"),
    ("Verify you are human", "captcha"),
    ("Prove you're human", "captcha"),
    ("CAPTCHA", "captcha"),
    ("不審なアクティビティ", "warning"),
    ("unusual activity", "warning"),
    ("自動化された動作", "warning"),
    ("automated behavior", "warning"),
)
KIND_JA = {
    "lock": "ロックの画面",
    "suspended": "凍結の画面",
    "verify": "本人確認の画面",
    "captcha": "CAPTCHA の画面",
    "warning": "警告の画面",
    "login_redirect": "ログイン画面への転送が続く口座でも戻らない",
}
# 続けて転送を数える時、前の転送からこの時間を過ぎていたら別の便と見て数え直す
STREAK_WINDOW = timedelta(hours=3)


class XAccountDanger(Exception):
    """警告・ロック・本人確認・CAPTCHA の画面を見た（札は書いた）."""

    def __init__(self, kind: str, url: str = "") -> None:
        super().__init__(f"{KIND_JA.get(kind, kind)}: {url}")
        self.kind = kind
        self.url = url


def _root() -> Path:
    env = os.environ.get("INFLUX_ROOT")
    if env:
        return Path(env)
    if Path("/app/scripts").exists() and Path("/app/data").exists():
        return Path("/app")
    return Path(__file__).resolve().parent.parent


def guard_dir() -> Path:
    env = os.environ.get("X_GUARD_DIR")
    return Path(env) if env else _root() / "data" / "x_guard"


def stop_path() -> Path:
    return guard_dir() / "STOP.json"


def streak_path() -> Path:
    return guard_dir() / "login_streak.json"


def events_path() -> Path:
    return guard_dir() / "events.jsonl"


def _now() -> datetime:
    return datetime.now(JST)


def _event(row: Dict[str, Any]) -> None:
    try:
        p = events_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": _now().isoformat(timespec="seconds"), **row}, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001  記録が書けなくても止めは続ける
        pass


# ---- 札 ----
def read_stop() -> Optional[Dict[str, Any]]:
    p = stop_path()
    if not p.exists():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {"kind": "unknown"}
    except Exception:  # noqa: BLE001  読めない札も「止まっている」と見る（安全側）
        return {"kind": "unknown", "detail": "札を読めない"}


def trip(kind: str, script: str, url: str = "", detail: str = "") -> Dict[str, Any]:
    """札を書く（既にあれば最初の札を残し、出来事だけ足す）."""
    row = {"kind": kind, "kind_ja": KIND_JA.get(kind, kind), "script": script,
           "url": (url or "")[:300], "detail": (detail or "")[:300],
           "at": _now().isoformat(timespec="seconds")}
    _event({"event": "trip", **row})
    p = stop_path()
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(row, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
    print(f"X_GUARD_STOP {row['kind_ja']}（{script}）— C の自動を全部止めた。再開は人が決める", file=sys.stderr)
    return row


def assert_not_stopped(script: str, rec: Any = None) -> None:
    """札があれば何もせずに終わる（記録は skipped・終了コード 5）."""
    st = read_stop()
    if st is None:
        return
    msg = f"X_GUARD_STOPPED {st.get('kind_ja') or st.get('kind')}（{st.get('at', '?')}・{st.get('script', '?')}）の札があるので動かない"
    print(msg, file=sys.stderr)
    _event({"event": "skipped", "script": script})
    if rec is not None:
        try:
            rec.guard = None
            rec.skip(f"守りの止め: {st.get('kind_ja') or st.get('kind')}")
            rec.finish(EXIT_GUARD_STOPPED, "skipped")
        except Exception:  # noqa: BLE001
            pass
    raise SystemExit(EXIT_GUARD_STOPPED)


# ---- 画面の見分け ----
def classify(url: str, title: str = "", body_head: str = "", has_tweets: bool = False) -> Optional[str]:
    u = (url or "").lower()
    for mark, kind in DANGER_URL_MARKERS:
        if mark in u:
            return kind
    if has_tweets:
        return None   # 投稿のある画面の本文は見ない（投稿の「凍結」「本人確認」で止めない）
    text = f"{title or ''}\n{(body_head or '')[:3000]}"
    for mark, kind in DANGER_TEXT_MARKERS:
        if mark.lower() in text.lower():
            return kind
    return None


def inspect_page(page: Any) -> Optional[str]:
    """playwright の page を見て、危ない画面なら種類を返す（見られない所は飛ばす）."""
    url = ""
    try:
        url = page.url or ""
    except Exception:  # noqa: BLE001
        pass
    kind = classify(url)
    if kind:
        return kind
    try:
        has_tweets = page.locator('[data-testid="tweet"], article').count() > 0
    except Exception:  # noqa: BLE001
        has_tweets = False
    if has_tweets:
        return None
    title = body = ""
    try:
        title = page.title() or ""
    except Exception:  # noqa: BLE001
        pass
    try:
        body = page.evaluate("() => (document.body && document.body.innerText || '').slice(0, 3000)") or ""
    except Exception:  # noqa: BLE001
        pass
    try:
        frames = " ".join((f.url or "") for f in page.frames)
        if "arkoselabs" in frames.lower() or "captcha" in frames.lower():
            return "captcha"
    except Exception:  # noqa: BLE001
        pass
    return classify(url, title, body, has_tweets=False)


def check_page(page: Any, script: str) -> None:
    """危ない画面なら札を書いて XAccountDanger を投げる."""
    kind = inspect_page(page)
    if kind:
        url = ""
        try:
            url = page.url or ""
        except Exception:  # noqa: BLE001
            pass
        trip(kind, script, url)
        raise XAccountDanger(kind, url)


# ---- ログイン画面への転送が続くか ----
def _read_streak() -> Dict[str, Any]:
    try:
        d = json.loads(streak_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _write_streak(d: Dict[str, Any]) -> None:
    p = streak_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def note_target(script: str, target: str, walled: bool, url: str = "") -> bool:
    """1 つの口座・語を開いた結果を足す。転送が続けて 2 つ（前の転送から 3 時間の内）になったら札を書いて True.

    ログインできた画面を見たら数え直す（1 口座だけの転送で後で戻った便は止めない）。
    数えは台本をまたいで持つ（us-watchlist のように 1 人ずつ別の台本を起こす便でも続けて数えられる）。
    """
    now = _now()
    d = _read_streak()
    if not walled:
        if d.get("count"):
            _event({"event": "login_recovered", "script": script, "target": target, "after": d.get("count")})
        _write_streak({"count": 0, "last": None})
        return False
    last = d.get("last")
    count = int(d.get("count") or 0)
    try:
        if last and now - datetime.fromisoformat(last) > STREAK_WINDOW:
            count = 0
    except ValueError:
        count = 0
    count += 1
    targets = (d.get("targets") or [])[-4:] + [f"{script}:{target}"]
    _write_streak({"count": count, "last": now.isoformat(timespec="seconds"), "targets": targets})
    _event({"event": "login_redirect", "script": script, "target": target, "count": count, "url": url[:200]})
    if count >= 2:
        trip("login_redirect", script, url, "続けて転送: " + " → ".join(targets[-2:]))
        return True
    return False


def confirm_login_after_wall(page: Any, script: str, first_target: str, first_url: str = "",
                             is_wall=None) -> bool:
    """壁が出たらすぐ止まる台本（1 回の壁で便を打ち切る物）用: ホームを 1 回だけ開き直して確かめる.

    ホームでも転送なら「続く口座でも戻らない」と見て札を書き True。ホームが開ければ数え直して False。
    is_wall: URL を受けて壁かを返す関数（bookmarks_keyword_digest_collect_browser.is_login_wall_url）。
    """
    note_target(script, first_target, True, first_url)
    url = ""
    try:
        page.goto("https://x.com/home", wait_until="domcontentloaded", timeout=30_000)
        page.wait_for_timeout(2500)
        url = page.url or ""
    except Exception as exc:  # noqa: BLE001  開けない時は確かめられない＝札は書かない（壁で便は止まっている）
        _event({"event": "confirm_failed", "script": script, "error": f"{type(exc).__name__}"})
        return False
    try:
        check_page(page, script)
    except XAccountDanger:
        return True
    walled = bool(is_wall(url)) if is_wall else ("login" in url.lower())
    return note_target(script, "home", walled, url)


# ---- 手で外す（オーナーだけ） ----
def resume(by: str = "owner") -> Optional[Path]:
    """札を外す。消さずに STOP.resumed-<時刻>.json へ名前を替えて残す."""
    p = stop_path()
    if not p.exists():
        return None
    dst = p.with_name(f"STOP.resumed-{_now().strftime('%Y%m%d-%H%M%S')}.json")
    os.replace(p, dst)
    _write_streak({"count": 0, "last": None})
    _event({"event": "resume", "by": by, "kept_as": dst.name})
    return dst
