#!/usr/bin/env python3
"""毎朝の AI日報の先頭に置く「X の集め・用途ごとの 5 行」を作る（P-ENV-335 企画 §6・§9・2026-11-29 案 2）.

照らす物（読むだけ・X は開かない・合鍵の中身は読まない）:
  - configs/x_run_schedule.json   … 便の予定の表（時刻・用途・台本）
  - data/x_runs/run_log.jsonl     … 全部の便の 1 行の記録（collector/x_run_record.py が書く）
  - pokeca の 2 時間おきの便の .err の「[x] done:」行・夜の便の .err（influx の外・1 行の記録はまだ書かない）
  - 週 1 のリサーチのログ（止まった日を出すだけ・止まりそのものは直さない）
  - data/x_price_watch/watch_log.jsonl（相場の 1 日だけの跳び＝波になっていない候補）
  - data/x_guard/STOP.json（守りの札）と x_profiles/maaaki/cookies.json の更新時刻（stat だけ）

出す物: 見出し（## ）を含まない Markdown の塊。日報の「# AI日報 — 日付」の直下・最初の節より上に入る
（~/.claude/scripts/ai_daily_report_run.sh の x_youto_ran）。行頭の印: 🔴＝動かなかった便・失敗した便・札
／🟡＝一部の失敗・上限で切れた・不明の 0 件／🟢＝ほか／⚪＝予定も記録も無い。
人・語ごとに続けて失敗した回数は 3 回で黄・7 回で赤。色が変わった時だけ --notify で Mac に知らせる
（前の色は data/x_runs/report_state.json・--save-state の時だけ書く）。

使い方:
  /usr/bin/python3 scripts/x_youto_report.py                       # 直近 24 時間
  /usr/bin/python3 scripts/x_youto_report.py --notify --save-state # 日報の台本から
  /usr/bin/python3 scripts/x_youto_report.py --check-schedule      # 予定の表と launchd の plist の食い違い（あれば終了 1）
ホストの /usr/bin/python3（3.9）で動く。標準ライブラリだけ。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from collector.x_run_record import read_runs, run_log_path  # noqa: E402
from collector import x_account_guard as guard  # noqa: E402

JST = timezone(timedelta(hours=9))
SCHEDULE = ROOT / "configs" / "x_run_schedule.json"
PRICE_CONFIG = ROOT / "configs" / "x_price_watch.json"
WATCH_LOG = ROOT / "data" / "x_price_watch" / "watch_log.jsonl"
COOKIES = ROOT / "x_profiles" / "maaaki" / "cookies.json"
LAUNCH_AGENTS = Path.home() / "Library" / "LaunchAgents"
YELLOW_AT, RED_AT = 3, 7
MARK = {"red": "🔴", "yellow": "🟡", "green": "🟢", "none": "⚪"}
COLOR_JA = {"red": "赤", "yellow": "黄", "green": "緑", "none": "無し"}

_DONE_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\] \[x\] done: .*?fetched=(\d+)")
_RW_DONE_RE = re.compile(r"週次リサーチ完了: - (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})")
_RW_TIME_RE = re.compile(r'time="(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})')
_RW_PRE_COLLECT_FATAL = ("一時ディレクトリ作成失敗", "Docker 起動失敗")  # 集める前にしか出ない止まり（research_weekly_launchd.sh の fail）


# ---- 読む ----
def load_schedule(path: Optional[Path] = None) -> dict:
    return json.loads((path or SCHEDULE).read_text(encoding="utf-8"))


def parse_ts(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=JST)


def expand(p: str) -> Path:
    return Path(os.path.expanduser(p))


def occurrences(job: dict, start: datetime, end: datetime) -> List[datetime]:
    """予定の表の時刻のうち、窓の中に入る物（weekday は launchd と同じ 0=日曜）."""
    out: List[datetime] = []
    day = (start - timedelta(days=1)).date()
    while day <= end.date():
        for t in job.get("times") or []:
            wd = t.get("weekday")
            if wd is not None and (day.isoweekday() % 7) != int(wd):
                continue
            occ = datetime(day.year, day.month, day.day, int(t.get("hour", 0)), int(t.get("minute", 0)), tzinfo=JST)
            if start <= occ < end:
                out.append(occ)
        day += timedelta(days=1)
    return sorted(out)


def row_matches(job: dict, row: dict) -> bool:
    if row.get("job") and row.get("job") == job.get("job"):
        return True
    if row.get("script") not in (job.get("scripts") or []):
        return False
    tg = row.get("target")
    if job.get("targets") and tg not in job["targets"]:
        return False
    if job.get("exclude_targets") and tg in job["exclude_targets"]:
        return False
    return True


# ---- 便ごとに照らす ----
def check_run_log_job(job: dict, rows: List[dict], start: datetime, now: datetime,
                      since: Optional[datetime] = None) -> Dict[str, Any]:
    """予定の回ごとに、その回の時刻から猶予の間に 1 行があるか.

    since（記録を始めた時＝記録の一番古い行）より前の回は、記録が無くて当たり前なので数えない。
    """
    grace = timedelta(minutes=int(job.get("grace_min", 120)))
    occ = [o for o in occurrences(job, start - grace, now) if o + grace <= now and o + grace > start
           and (since is None or o >= since)]
    mine = [r for r in rows if row_matches(job, r)]
    missed = []
    for o in occ:
        hit = [r for r in mine if (t := parse_ts(r.get("started_at"))) and o - timedelta(minutes=10) <= t <= o + grace]
        if not hit:
            missed.append(o)
    in_win = [r for r in mine if (t := parse_ts(r.get("started_at"))) and start <= t <= now]
    return {"expected": len(occ), "missed": missed, "rows": in_win}


def check_pokeca_err(job: dict, start: datetime, now: datetime) -> Dict[str, Any]:
    """2 時間おきの便: .err の「[x] done:」行の時刻で数える（読むだけ）."""
    p = expand(job.get("log", ""))
    done: List[Tuple[datetime, int]] = []
    if p.exists():
        for line in _tail_lines(p, 20000):
            m = _DONE_RE.match(line)
            if m:
                t = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=JST)
                if start <= t <= now:
                    done.append((t, int(m.group(2))))
    expected = int(round(int(job.get("per_day", 12)) * (now - start).total_seconds() / 86400))
    return {"expected": expected, "done": len(done), "toreta": sum(n for _, n in done),
            "short": max(0, expected - len(done) - 1)}  # 1 回は走り中・時刻のずれとして見逃す


def check_pokeca_night(job: dict, start: datetime, now: datetime) -> Dict[str, Any]:
    """夜の便: 時刻の無いログ＝更新時刻が窓の中で、最後の行に「既に実行中」「FAIL」があれば失敗."""
    p = expand(job.get("log", ""))
    if not p.exists():
        return {"fail": None}
    mt = datetime.fromtimestamp(p.stat().st_mtime, JST)
    if not (start <= mt <= now):
        return {"fail": None}
    tail = " ".join(_tail_lines(p, 6))
    if "既に実行中" in tail:
        return {"fail": "既に実行中（前の回の鍵が残っている）"}
    if "FAIL" in tail:
        return {"fail": "FAIL の行がある"}
    return {"fail": None}


def research_weekly_state(log: Path) -> Dict[str, Any]:
    """週 1 のリサーチのログを回ごとに分け、最後の回が止まったかと、最後まで通った回の日付を返す."""
    if not log.exists():
        return {"last": None}
    runs: List[List[str]] = []
    cur: List[str] = []
    # 回の区切り（ログに回の始まりの印が無い＝うまく終わった回は通知だけで行を残さない・2026-11-29 Codex 読み直し）:
    #   ① FATAL の行でその回は終わる（台本が止まる）
    #   ② 同じ回に 2 つ目の「=== Phase 2」が来たら次の回
    #   ③ docker の time= の日付が、その回の日付と変わったら次の回
    #   ④ 集める前にしか出ない FATAL（Docker 起動失敗など）は、前の回に付けず 1 つの回にする
    #   台本（research_weekly_launchd.sh）は別の会話が直している最中なので、印を足さず読む側で分ける
    def _day(ln: str) -> Optional[str]:
        mm = _RW_TIME_RE.search(ln) or _RW_DONE_RE.search(ln)
        return mm.group(1) if mm else None

    cur_day: Optional[str] = None
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        has_p2 = any(x.startswith("=== Phase 2") for x in cur)
        d = _day(line)
        if cur and ((line.startswith("=== Phase 2") and has_p2)
                    or (d and cur_day and d != cur_day)
                    or (line.startswith("FATAL") and has_p2 and any(w in line for w in _RW_PRE_COLLECT_FATAL))):
            runs.append(cur)
            cur, cur_day = [], None
        cur.append(line)
        cur_day = cur_day or d
        if line.startswith("FATAL"):
            runs.append(cur)
            cur, cur_day = [], None
    if cur:
        runs.append(cur)

    def info(lines: List[str]) -> Dict[str, Any]:
        date = None
        for ln in lines:
            m = _RW_DONE_RE.search(ln) or _RW_TIME_RE.search(ln)
            if m:
                date = m.group(1)
                break
        fatal = next((ln for ln in reversed(lines) if ln.startswith("FATAL")), None)
        done = any("週次リサーチ完了" in ln for ln in lines)
        return {"date": date, "fatal": fatal, "ok": done and not fatal}

    infos = [info(r) for r in runs]
    if not infos:
        return {"last": None}
    last = infos[-1]
    if not last.get("date"):
        last["date"] = datetime.fromtimestamp(log.stat().st_mtime, JST).strftime("%Y-%m-%d")
    ok_dates = [i["date"] for i in infos if i["ok"] and i["date"]]
    return {"last": last, "last_ok": ok_dates[-1] if ok_dates else None}


def price_candidates(watch_log: Path, now: datetime, labels: Dict[str, str], days: int = 2) -> List[dict]:
    """相場の 1 日だけの跳び（price_watch_alert が watch とした物・波になっていない）."""
    if not watch_log.exists():
        return []
    rows = []
    for line in _tail_lines(watch_log, 2000):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        rows.append(r)
    if not rows:
        return []
    latest = max(r.get("date", "") for r in rows)
    if latest < (now - timedelta(days=days)).strftime("%Y-%m-%d"):
        return []
    out = [r for r in rows if r.get("date") == latest]
    for r in out:
        r["label"] = labels.get(r.get("query_id", ""), r.get("query_id", ""))
    return sorted(out, key=lambda r: -(r.get("z") or 0))


def failure_streaks(rows: List[dict]) -> Dict[str, int]:
    """人・語ごとに、続けて失敗した回数（台本ごとに分ける・取れた回で 0 に戻す）."""
    st: Dict[str, int] = {}
    for r in sorted(rows, key=lambda x: x.get("started_at") or ""):
        if r.get("status") == "skipped":
            continue
        s = r.get("script", "")
        for t in r.get("ok_targets") or []:
            st[f"{s}:{t}"] = 0
        for t in r.get("failed_targets") or []:
            k = f"{s}:{t}"
            st[k] = st.get(k, 0) + 1
    return {k: v for k, v in st.items() if v > 0}


def streak_color(n: int) -> str:
    return "red" if n >= RED_AT else ("yellow" if n >= YELLOW_AT else "green")


def _tail_lines(p: Path, n: int) -> List[str]:
    try:
        with open(p, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - n * 200))
            data = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    return data.splitlines()[-n:]


def _short(s: str, n: int = 24) -> str:
    s = str(s)
    return s if len(s) <= n else s[: n - 1] + "…"


# ---- 組み立て ----
def build(now: datetime, sched: dict, rows: List[dict]) -> Tuple[List[str], Dict[str, str]]:
    start = now - timedelta(hours=24)
    names = sched.get("youto_names", {})
    jobs = [j for j in sched.get("jobs", []) if j.get("registered", True)]
    per: Dict[int, Dict[str, Any]] = {y: {"jobs": 0, "expected": 0, "missed": [], "rows": [], "extra_fail": [],
                                         "extra_toreta": 0, "extra_uteta": 0, "notes": []} for y in range(1, 6)}
    rw_state = None
    stamps = [t for t in (parse_ts(r.get("started_at")) for r in rows) if t]
    since = min(stamps) - timedelta(minutes=10) if stamps else now  # 記録が 1 行も無い間は動かなかった便を数えない
    for j in jobs:
        y = int(j["youto"])
        P = per[y]
        P["jobs"] += 1
        ev = j.get("evidence", "run_log")
        if ev == "run_log":
            c = check_run_log_job(j, rows, start, now, since)
            P["expected"] += c["expected"]
            P["missed"] += [f"{j['name']} {o.strftime('%-m/%-d %H:%M')}" for o in c["missed"]]
        elif ev == "pokeca_err":
            c = check_pokeca_err(j, start, now)
            P["expected"] += c["expected"]
            P["extra_toreta"] += c["toreta"]
            P["extra_uteta"] += c["done"]
            P["notes"].append(f"{j['name']} {c['done']}/{c['expected']} 回")
            if c["short"]:
                P["missed"].append(f"{j['name']} {c['short']} 回足りない")
        elif ev == "pokeca_night":
            c = check_pokeca_night(j, start, now)
            if c["fail"]:
                P["extra_fail"].append(f"{j['name']}: {c['fail']}")
        elif ev == "research_log":
            rw_state = research_weekly_state(expand(j.get("log", "")))
            grace = timedelta(minutes=int(j.get("grace_min", 720)))
            occ = [o for o in occurrences(j, now - timedelta(days=8), now) if o + grace <= now]
            last = (rw_state or {}).get("last") or {}
            if occ and last.get("date") and last["date"] < occ[-1].strftime("%Y-%m-%d"):
                P["missed"].append(f"{j['name']} {occ[-1].strftime('%-m/%-d')}")
    # 予定の表に無い便（調べ物など）の行も用途で数える
    for r in rows:
        t = parse_ts(r.get("started_at"))
        if t and start <= t <= now:
            y = int(r.get("youto") or 0)
            if y in per:
                per[y]["rows"].append(r)

    lines = [f"**X の集め・用途ごと**（{start.strftime('%-m/%-d %H:%M')}〜{now.strftime('%-m/%-d %H:%M')}・"
             f"🔴 動かなかった便・失敗 ／ 🟡 一部の失敗・上限で切れた・不明の 0 件）"]
    colors: Dict[str, str] = {}
    labels = _price_labels()
    for y in range(1, 6):
        P = per[y]
        rs = P["rows"]
        real = [r for r in rs if r.get("status") != "skipped"]
        uteta = sum(int(r.get("uteta") or 0) for r in real) + P["extra_uteta"]
        toreta = sum(int(r.get("toreta") or 0) for r in real) + P["extra_toreta"]
        hz = sum(int(r.get("honto_zero") or 0) for r in real)
        fz = sum(int(r.get("fumei_zero") or 0) for r in real)
        cut = sum(int(r.get("cut_total") or 0) for r in real)
        fails = sum(int(r.get("fails") or 0) for r in real) + len(P["extra_fail"])
        failed_runs = [r for r in real if r.get("status") == "failed"]
        guards = [r.get("guard") for r in rs if r.get("guard")]
        skipped = [r for r in rs if r.get("status") == "skipped"]
        if P["missed"] or failed_runs or guards or P["extra_fail"]:
            col = "red"
        elif fails or cut or fz or skipped or (y == 5 and ((rw_state or {}).get("last") or {}).get("fatal")):
            col = "yellow"  # 週 1 のリサーチが止まったままの間は投資の行を黄にする（止まりは別の作業記録で直している）
        elif P["jobs"] or rs:
            col = "green"
        else:
            col = "none"
        colors[f"youto:{y}"] = col
        ft = sorted({_short(t) for r in real for t in (r.get("failed_targets") or [])})
        parts = [f"{MARK[col]} {names.get(str(y), y)}"]
        if P["jobs"]:
            parts.append(f"予定 {P['expected']} 回（便 {P['jobs']}）")
        else:
            parts.append(f"記録 {len(rs)} 回")
        parts += [f"打てた {uteta}", f"取れた {toreta} 件", f"本当に 0 件 {hz}", f"不明の 0 件 {fz}",
                  f"上限で切れた {cut}", f"失敗 {fails}" + (f"（{'・'.join(ft[:3])}{' ほか' if len(ft) > 3 else ''}）" if ft else ""),
                  f"動かなかった便 {len(P['missed'])}" + (f"（{'・'.join(P['missed'][:3])}）" if P["missed"] else "")]
        if skipped:
            parts.append(f"飛ばした {len(skipped)}（{'・'.join(sorted({str(r.get('skipped_reason')) for r in skipped}))}）")
        if guards:
            parts.append(f"札 {'・'.join(sorted(set(guards)))}")
        lines.append("- " + "｜".join(parts))
        for n in P["notes"]:
            lines.append(f"  - {n}")
        for e in P["extra_fail"]:
            lines.append(f"  - 失敗: {e}")
        if y == 4:
            cands = price_candidates(WATCH_LOG, now, labels)
            if cands:
                txt = "・".join(f"「{_short(c['label'], 16)}」{c.get('count')} 件（z {c.get('z')}）" for c in cands[:3])
                lines.append(f"  - 1 日だけの跳び {len(cands)} 語＝兆しではなく候補（波になっていない・{cands[0].get('date')}）: {txt}"
                             + (" ほか" if len(cands) > 3 else ""))
        if y == 5 and rw_state is not None:
            last = rw_state.get("last") or {}
            if last.get("fatal"):
                why = last["fatal"].replace("FATAL: 週次停止: ", "")
                why = re.sub(r"（生出力:.*?）", "", why)
                lines.append(f"  - 週 1 のリサーチ: {last.get('date')} の回で止まった（{_short(why, 40)}）・"
                             f"最後まで通った回 {rw_state.get('last_ok') or '記録の中に無し'}")
            elif last:
                lines.append(f"  - 週 1 のリサーチ: {last.get('date')} の回は最後まで通った")

    # 人・語ごとに続けて失敗した回数
    streaks = failure_streaks(rows)
    bad = sorted(((k, v) for k, v in streaks.items() if v >= YELLOW_AT), key=lambda kv: -kv[1])
    for k, v in streaks.items():
        colors[f"streak:{k}"] = streak_color(v)
    if bad:
        txt = "・".join(f"{MARK[streak_color(v)]}{_short(_who(k), 20)} {v} 回" for k, v in bad[:5])
        lines.append(f"- 続けて失敗（3 回で黄・7 回で赤）: {txt}" + (f" ほか {len(bad) - 5}" if len(bad) > 5 else ""))

    lines.append("- " + guard_line(now, sched, rows))
    return lines, colors


def guard_line(now: datetime, sched: dict, rows: List[dict]) -> str:
    st = guard.read_stop()
    if st:
        g = (f"🔴 守りの札あり（{guard.KIND_JA.get(st.get('kind'), st.get('kind'))}・{_short(st.get('at', ''), 16)}・"
             f"{st.get('script')}）＝@twittora_ の自動は全部止まっています。外すのはあなた: "
             f"`/usr/bin/python3 scripts/x_guard.py --resume`")
    else:
        g = "守りの札なし"
    if COOKIES.exists():
        days = (now - datetime.fromtimestamp(COOKIES.stat().st_mtime, JST)).days
        g += f"｜合鍵を入れてから {days} 日"
    else:
        g += "｜合鍵のファイルが無い"
    prog = []
    for a in (sched.get("furi_hazushi") or {}).get("order", []):
        if not a.get("since"):
            continue
        n = sum(1 for r in rows if r.get("script") == a["script"] and r.get("status") in ("run", "partial")
                and (r.get("date") or "") >= a["since"])
        prog.append(f"{a['id']} {min(n, a['need_runs'])}/{a['need_runs']} 回")
    if prog:
        g += "｜隠す指定を外した便: " + "・".join(prog)
    return g


def _price_labels() -> Dict[str, str]:
    try:
        cfg = json.loads(PRICE_CONFIG.read_text(encoding="utf-8"))
        return {q["id"]: q.get("q", q["id"]) for q in cfg.get("queries", []) if q.get("id")}
    except (OSError, ValueError, KeyError):
        return {}


# ---- 色が変わった時だけ知らせる ----
def state_path() -> Path:
    return run_log_path().parent / "report_state.json"


def changed_colors(old: Dict[str, str], new: Dict[str, str]) -> List[Tuple[str, str, str]]:
    """人・語ごとの続けて失敗の色が、黄か赤へ変わった物だけ（用途の行の色では知らせない）."""
    out = []
    for k, c in new.items():
        if not k.startswith("streak:"):
            continue
        prev = old.get(k, "green")
        if c != prev and c in ("yellow", "red"):
            out.append((k, prev, c))
    return out


def _who(key: str) -> str:
    """streak:<台本>:<人・語> → 人・語."""
    return key.split(":", 2)[-1]


def notify(text: str) -> None:
    safe = text.replace('"', "").replace("\\", "")[:200]
    subprocess.run(["osascript", "-e", f'display notification "{safe}" with title "X の集め"'],
                   check=False, capture_output=True)


# ---- 予定の表と plist の食い違い ----
def check_schedule(sched: dict, agents: Path = LAUNCH_AGENTS) -> List[str]:
    out = []
    for j in sched.get("jobs", []):
        if not j.get("registered", True) or not str(j.get("job", "")).startswith("com."):
            continue
        p = agents / f"{j['job']}.plist"
        if not p.exists():
            out.append(f"{j['job']}: plist が無い")
            continue
        try:
            d = json.loads(subprocess.run(["plutil", "-convert", "json", "-o", "-", str(p)],
                                          capture_output=True, text=True, check=True).stdout)
        except (subprocess.CalledProcessError, ValueError, OSError) as e:
            out.append(f"{j['job']}: plist を読めない（{type(e).__name__}）")
            continue
        if "interval_sec" in j:
            if int(d.get("StartInterval", -1)) != int(j["interval_sec"]):
                out.append(f"{j['job']}: 間隔 表 {j['interval_sec']} 秒・plist {d.get('StartInterval')}")
            continue
        sci = d.get("StartCalendarInterval")
        sci = sci if isinstance(sci, list) else ([sci] if sci else [])
        got = sorted((x.get("Weekday"), x.get("Hour"), x.get("Minute")) for x in sci)
        want = sorted((t.get("weekday"), t.get("hour"), t.get("minute")) for t in j.get("times", []))
        if got != want:
            out.append(f"{j['job']}: 時刻 表 {want}・plist {got}")
    return out


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="X の集め・用途ごとの 5 行（AI日報の先頭）")
    ap.add_argument("--now", default=None, help="試し用（ISO の時刻）")
    ap.add_argument("--notify", action="store_true", help="色が変わった時だけ Mac に知らせる")
    ap.add_argument("--save-state", action="store_true", help="今の色を report_state.json に書く")
    ap.add_argument("--check-schedule", action="store_true")
    args = ap.parse_args(argv)
    sched = load_schedule()
    if args.check_schedule:
        bad = check_schedule(sched)
        print("\n".join(bad) if bad else "予定の表と plist は合っている")
        return 1 if bad else 0
    now = parse_ts(args.now) if args.now else datetime.now(JST)
    rows = read_runs()
    lines, colors = build(now, sched, rows)
    sp = state_path()
    old = {}
    if sp.exists():
        try:
            old = json.loads(sp.read_text(encoding="utf-8")).get("colors", {})
        except (OSError, ValueError):
            old = {}
    ch = changed_colors(old, colors)
    if ch:
        lines.append("- 色が変わった: " + "・".join(f"続けて失敗 {_short(_who(k), 20)} {COLOR_JA[a]}→{COLOR_JA[b]}"
                                               for k, a, b in ch[:5]))
        if args.notify:
            notify("色が変わった: " + "・".join(f"{_short(_who(k), 16)} {COLOR_JA[b]}" for k, _, b in ch[:3]))
    if args.save_state:
        sp.parent.mkdir(parents=True, exist_ok=True)
        tmp = sp.with_suffix(".tmp")
        tmp.write_text(json.dumps({"at": now.isoformat(timespec="seconds"), "colors": colors}, ensure_ascii=False),
                       encoding="utf-8")
        tmp.replace(sp)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
