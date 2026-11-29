"""X の全部の便が終わる時に書く「同じ形の 1 行」（P-ENV-335 企画 版 5.3 §6・2026-11-29 案 2）.

置き場: data/x_runs/run_log.jsonl（ホストでは influx/data/x_runs/・コンテナでは /app/data/x_runs/）。
1 行の中身（企画 §6 の 11 項目＋見分けの欄）:
  date / started_at / ended_at   … 便の日付（日本時間）と始まり・終わり
  job / script / target          … どの便か（launchd の名前が分かれば job・台本名・口座など）
  youto / michi / kind           … 用途 1〜5・道（C=ログインした X / Y=Yahoo / S=syndication・fxtwitter / A=公式）・今の便 ima か新しい便 atarashii か
  yotei / uteta / toreta         … 予定の数（検索・口座）・打てた数・取れた件数
  honto_zero / fumei_zero        … 本当に 0 件と確かめた数・0 件だが確かめられず「不明」の数
  cut / cut_total                … 上限で切れた所ごとの件数（例 {"fulltext_cap": 200}）と合計
  fails / fail_reasons / failed_targets / ok_targets … 失敗の数と理由・失敗した語や人・取れた語や人（続けて失敗した回数は AI日報の側で数える）
  page_sends / cost_yen          … ページ送りの数（数えていなければ null）・使ったお金（0 円の道は 0）
  status / exit_code / guard     … run・partial・failed・skipped（x_collect.py の 4 つの状態にそろえる）・終了コード・守りの止めの種類

「本当に 0 件」の決め（企画 §6）: その検索そのものが読み込みの失敗・時間切れ無しに終わり、画面の「結果なし」の印を
見た時だけ。どちらかが欠ければ「不明」。取れない数字は 0 でなく null（＝不明）で書く。

使い方:
    rec = RunRecord("x_watchlist_tracer", youto=2, michi="C", yotei=30)
    rec.install_atexit()          # 途中で落ちても「failed・記録なしで終わった」の 1 行を残す
    rec.ok("handle", 10) / rec.fail("handle", "TimeoutError") / rec.add_cut("fulltext_cap", 200)
    rec.finish(exit_code)         # 1 回だけ書く（2 回目以降は何もしない）

標準ライブラリだけ・Python 3.9（ホストの /usr/bin/python3）とコンテナの両方で動く。
"""
from __future__ import annotations

import atexit
import json
import os
import socket
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

try:  # fcntl は macOS / Linux にある。無い所では鍵なしで足す
    import fcntl  # type: ignore
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore

JST = timezone(timedelta(hours=9))
STATUSES = ("run", "partial", "failed", "skipped")
MAX_REASONS = 20      # 理由の一覧は 20 まで（1 行を太らせない・数は fails に全部入る）
MAX_TARGETS = 400     # 語・人の一覧の上限（週 1 の 109 検索・投資 21 人・信頼 259 人が入る大きさ）


def influx_root() -> Path:
    """コンテナでは /app、ホストではこのファイルの 2 つ上（influx の根）."""
    env = os.environ.get("INFLUX_ROOT")
    if env:
        return Path(env)
    if Path("/app/scripts").exists() and Path("/app/data").exists():
        return Path("/app")
    return Path(__file__).resolve().parent.parent


def run_log_path() -> Path:
    env = os.environ.get("X_RUN_LOG")
    if env:
        return Path(env)
    return influx_root() / "data" / "x_runs" / "run_log.jsonl"


def now_jst() -> datetime:
    return datetime.now(JST)


def append_line(path: Path, row: Dict[str, Any]) -> None:
    """1 行を鍵つきで足す（同じ時に走る便どうしで行が混ざらないように）."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(row, ensure_ascii=False) + "\n"
    with open(path, "a", encoding="utf-8") as fh:
        if fcntl is not None:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX)
            except OSError:
                pass
        fh.write(line)
        fh.flush()


class RunRecord:
    """1 つの便の 1 行の記録."""

    def __init__(self, script: str, youto: int, michi: str = "C", yotei: Optional[int] = None,
                 kind: str = "ima", job: Optional[str] = None, target: Optional[str] = None,
                 log_path: Optional[Path] = None) -> None:
        self.script = script
        self.youto = int(youto)
        self.michi = michi
        self.yotei = yotei
        self.kind = kind
        # launchd は起こした便に XPC_SERVICE_NAME（便の名前）を渡す。docker exec の中では消えるので
        # 包みの台本が -e X_RUN_JOB=... で渡した時だけ入る。無ければ null（予定の表の側で台本名と時刻で照らす）
        self.job = job or os.environ.get("X_RUN_JOB") or _launchd_label()
        self.target = target
        self.log_path = log_path
        self.started = now_jst()
        self.uteta = 0
        self.toreta = 0
        self.honto_zero = 0
        self.fumei_zero = 0
        self.cut: Dict[str, int] = {}
        self.fails = 0
        self.fail_reasons: List[str] = []
        self.failed_targets: List[str] = []
        self.ok_targets: List[str] = []
        self.page_sends: Optional[int] = None
        self.cost_yen: Optional[float] = 0
        self.guard: Optional[str] = None
        self.skipped_reason: Optional[str] = None
        self.extra: Dict[str, Any] = {}
        self._written = False

    # ---- 数える ----
    def ok(self, target: Optional[str], n: int, zero_confirmed: Optional[bool] = None) -> None:
        """1 つの語・人を打てた。n=取れた件数。n==0 の時は zero_confirmed で本当に 0 件か不明かを分ける."""
        self.uteta += 1
        self.toreta += max(0, int(n or 0))
        if target is not None and len(self.ok_targets) < MAX_TARGETS:
            self.ok_targets.append(str(target))
        if not n:
            if zero_confirmed:
                self.honto_zero += 1
            else:
                self.fumei_zero += 1

    def fail(self, target: Optional[str], reason: str) -> None:
        self.fails += 1
        if len(self.fail_reasons) < MAX_REASONS:
            self.fail_reasons.append(str(reason)[:160])
        if target is not None and len(self.failed_targets) < MAX_TARGETS:
            self.failed_targets.append(str(target))

    def add_cut(self, name: str, n: int) -> None:
        """上限で黙って切れた分（企画 §6 の 4）。0 は足さない."""
        n = int(n or 0)
        if n > 0:
            self.cut[name] = self.cut.get(name, 0) + n

    def add_pages(self, n: int) -> None:
        self.page_sends = (self.page_sends or 0) + int(n or 0)

    def skip(self, reason: str) -> None:
        self.skipped_reason = reason

    # ---- 書く ----
    def decide_status(self, exit_code: int) -> str:
        if self.skipped_reason:
            return "skipped"
        if self.guard:
            return "failed"
        if (self.yotei and self.uteta == 0) or (exit_code != 0 and self.toreta == 0):
            return "failed"
        if self.fails or self.cut or exit_code != 0 or self.fumei_zero:
            return "partial"
        return "run"

    def to_row(self, exit_code: int, status: Optional[str] = None) -> Dict[str, Any]:
        ended = now_jst()
        st = status or self.decide_status(exit_code)
        if st not in STATUSES:
            st = "failed"
        row: Dict[str, Any] = {
            "v": 1,
            "date": self.started.date().isoformat(),
            "started_at": self.started.isoformat(timespec="seconds"),
            "ended_at": ended.isoformat(timespec="seconds"),
            "job": self.job,
            "script": self.script,
            "target": self.target,
            "youto": self.youto,
            "michi": self.michi,
            "kind": self.kind,
            "yotei": self.yotei,
            "uteta": self.uteta,
            "toreta": self.toreta,
            "honto_zero": self.honto_zero,
            "fumei_zero": self.fumei_zero,
            "cut": self.cut,
            "cut_total": sum(self.cut.values()),
            "fails": self.fails,
            "fail_reasons": self.fail_reasons,
            "failed_targets": self.failed_targets,
            "ok_targets": self.ok_targets,
            "page_sends": self.page_sends,
            "cost_yen": self.cost_yen,
            "status": st,
            "exit_code": int(exit_code),
            "guard": self.guard,
            "skipped_reason": self.skipped_reason,
            "host": socket.gethostname().split(".")[0],
        }
        if self.extra:
            row["extra"] = self.extra
        return row

    def finish(self, exit_code: int, status: Optional[str] = None) -> int:
        """1 回だけ書く。書けなくても便そのものは止めない（標準エラーに 1 行）。exit_code をそのまま返す."""
        if self._written:
            return exit_code
        self._written = True
        try:
            append_line(self.log_path or run_log_path(), self.to_row(exit_code, status))
        except Exception as exc:  # noqa: BLE001
            print(f"[x_run_record] 1 行の記録を書けなかった: {type(exc).__name__}: {str(exc)[:120]}",
                  file=__import__("sys").stderr)
        return exit_code

    def install_atexit(self) -> None:
        """finish を呼ばずに終わった（落ちた・途中の return 漏れ）時も 1 行を残す."""
        def _last() -> None:
            if not self._written:
                self.fail(None, "記録なしで終わった（台本が途中で落ちた疑い）")
                self.finish(1, "failed")
        atexit.register(_last)


def _launchd_label() -> Optional[str]:
    v = os.environ.get("XPC_SERVICE_NAME") or ""
    return v if v.startswith("com.") else None


def read_runs(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """記録を全部読む（壊れた行は飛ばす）."""
    p = path or run_log_path()
    if not p.exists():
        return []
    rows: List[Dict[str, Any]] = []
    with open(p, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(r, dict) and r.get("script"):
                rows.append(r)
    return rows
