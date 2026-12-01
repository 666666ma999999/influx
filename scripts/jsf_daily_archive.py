#!/usr/bin/env python3
"""日証金（日本証券金融）バルク CSV の日次アーカイバ。

taisyaku.jp は最新 1 営業日分のみを常に同一 URL で上書き配信するため
（過去分は一切保持されない）、日次でダウンロードして gzip 圧縮のうえ
自前アーカイブする。株式バックテスト用の再生成不可データなので、
確報の差し替えを検知したら上書きせず連番サフィックスで両方残す。

対象データセット（いずれも Shift_JIS/CP932・CRLF・ダブルクォート囲み）:
    zandaka       貸借取引残高（日付列: 申込日, 例 2026/07/02）
    shina         品貸料率（逆日歩）（日付列: 貸借申込日, 例 20260702）
    meigara       貸借取引対象銘柄（日付列: 貸借申込日, 例 20260706）
    seigenichiran 制限措置一覧（日付列なし。現行措置のスナップショット）

依存はすべて標準ライブラリ。pip install は一切不要（launchd からホスト
python3 で直接実行するため）。

通信の切れた晩の待ち（2026-12-01 追加・12-02 に一部だけ落ちた回へ広げた）: その回に落ちた
データセットが 1 つ以上あり、落ちたものが全部通信の失敗（名前の引き当て・つながらない・時間切れ）の
時は、取れたデータセットがあっても、NET_WAIT_SECONDS 秒おきに最大 NET_WAIT_MAX 回（既定 5 分×12 回
＝約 1 時間）待ち、最初に落ちたデータセットの URL を 1 回だけ軽く確かめ（HEAD）、通れば落ちたものだけを
取り直す（取れたものはもう一度取らない・結果はデータセットごとに最新に置き換える）。取り直しの後もまだ
落ちているものが全部通信の失敗なら、残りの回数で待ちを続ける（その時も落ちているものだけ取り直す）。
落ちたものに通信以外の失敗（404・形の変更・保存の失敗）が 1 つでも混ざる回は今までどおり待たない
（取り直しで通信以外の失敗に変わった時も、そこで待ちをやめる）。
Mac の通信が切れた晩の取り損ねで翌朝の点検（kpi_clock_sla.py）が FAIL になった 7 回（2026-07〜12・
4 種とも落ちた 4 回・最初の meigara だけ落ちた 3 回）を防ぐため。meigara だけの 3 回のうち 2 回（07-20・
11-05）は始まって 60〜90 秒の切れ。08-20 は予定より 13 分遅れの 19:43 に始まり、meigara の 4 回の試行が
22:09 まで続いて通らなかった（次の seigenichiran は取れたが終わったのは 23:26。Mac の眠りの見込み＝記録の
時刻の空きからの推定）。
取り先は同じ URL を上書きするが、困るのは主に翌朝の点検の不合格の知らせ（その晩の版が次の回と違う日もある）。
待ちと取り直しは archive_log.jsonl に dataset=None の行（net_wait / net_probe_fail / net_recovered /
net_giveup / net_stop）と、取り直しの行の "round"（何回目の待ちの後か）で残る。net_giveup は上限の回数まで
通らなかった時、net_stop は取り直しで通信以外の失敗に変わって待ちをやめた時（理由は "error"）。net_wait・
net_giveup・net_stop には、その時に落ちているものの名前の並び "failed" を入れる。点検は dataset=None の行を
数えず、同じ run_id の中ではデータセットごとに最後の行を見る＝取り直しが通れば点検も通る。

Usage:
    python3 scripts/jsf_daily_archive.py                     # 全データセット取得
    python3 scripts/jsf_daily_archive.py --datasets zandaka shina
    python3 scripts/jsf_daily_archive.py --status             # 直近実行サマリー表示
    python3 scripts/jsf_daily_archive.py --probe              # 1 件だけ軽く確かめる（HEAD・何も書かない）
    python3 scripts/jsf_daily_archive.py --net-wait-seconds 0.01 --net-wait-max 2   # 待ちを短くする（試験用）
"""
from __future__ import annotations

import argparse
import csv
import datetime
import errno
import gzip
import hashlib
import io
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).parent.parent
DATA_ROOT = PROJECT_ROOT / "data" / "jsf"
LOG_PATH = DATA_ROOT / "archive_log.jsonl"

JST = datetime.timezone(datetime.timedelta(hours=9))

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

TIMEOUT_SECONDS = 30
MAX_RETRIES = 3  # 初回 + 3 リトライ = 最大 4 試行
RETRY_INTERVAL_SECONDS = 20
HEADER_SCAN_LIMIT = 50  # ヘッダー行探索の走査上限（安全弁）

# 通信の切れた晩の待ち（2026-12-01・冒頭の説明参照）。試験では環境変数か引数で短くする。
NET_WAIT_SECONDS = 300  # 5 分おき（環境変数 JSF_NET_WAIT_SECONDS／--net-wait-seconds）
NET_WAIT_MAX = 12       # 最大 12 回＝約 1 時間（環境変数 JSF_NET_WAIT_MAX／--net-wait-max・0 で待たない）
PROBE_TIMEOUT_SECONDS = 30
# 通信の失敗とみなす OSError の番号（つながらない・時間切れ）。名前の引き当ては socket.gaierror で見る。
NETWORK_ERRNOS = frozenset(
    getattr(errno, name)
    for name in (
        "ENETDOWN", "ENETUNREACH", "ENETRESET", "ECONNABORTED", "ECONNRESET", "ENOTCONN",
        "ETIMEDOUT", "ECONNREFUSED", "EHOSTDOWN", "EHOSTUNREACH", "EADDRNOTAVAIL",
    )
    if hasattr(errno, name)
)

# dataset 名 -> (URL, 日付列名 or None)
DATASETS: dict[str, dict[str, Optional[str]]] = {
    "zandaka": {
        "url": "https://www.taisyaku.jp/data/zandaka.csv",
        "date_column": "申込日",
    },
    "shina": {
        "url": "https://www.taisyaku.jp/data/shina.csv",
        "date_column": "貸借申込日",
    },
    "meigara": {
        "url": "https://www.taisyaku.jp/data/meigara.csv",
        "date_column": "貸借申込日",
    },
    "seigenichiran": {
        "url": "https://www.taisyaku.jp/data/seigenichiran.csv",
        "date_column": None,
    },
}


def now_jst() -> datetime.datetime:
    """現在時刻を JST で返す（zoneinfo 非依存、固定オフセットのみ）。"""
    return datetime.datetime.now(JST)


def fetch_with_retry(
    url: str,
    timeout: int = TIMEOUT_SECONDS,
    max_retries: int = MAX_RETRIES,
    retry_interval: int = RETRY_INTERVAL_SECONDS,
) -> bytes:
    """指定 URL のバイト列を取得。失敗時は retry_interval 秒あけて最大 max_retries 回再試行。"""
    last_error: Optional[Exception] = None
    for attempt in range(max_retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            last_error = e
            if attempt < max_retries:
                time.sleep(retry_interval)
    raise RuntimeError(f"取得失敗（{max_retries + 1} 回試行）: {last_error}") from last_error


def is_network_error(exc: BaseException) -> bool:
    """通信の失敗（名前の引き当て・つながらない・時間切れ）なら True。

    取り先が HTTP で答えた失敗（404・503 など）・URL の形の誤り・保存の失敗などは False
    （待っても直らない＝今までどおり待たずに error）。fetch_with_retry の RuntimeError は
    __cause__ に元の例外を持つので、原因の鎖（__cause__ と URLError.reason）をたどって見る。
    """
    seen: set[int] = set()
    cur: Optional[BaseException] = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if isinstance(cur, urllib.error.HTTPError):
            return False  # 取り先が答えた＝通信は通っている
        if isinstance(cur, urllib.error.URLError):
            if isinstance(cur.reason, BaseException):
                cur = cur.reason
                continue
            return False  # 文字列の理由（unknown url type など）＝通信ではない
        if isinstance(cur, (socket.gaierror, socket.timeout, TimeoutError, ConnectionError)):
            return True
        if isinstance(cur, OSError) and cur.errno in NETWORK_ERRNOS:
            return True
        cur = cur.__cause__
    return False


def probe_network(url: str, timeout: float = PROBE_TIMEOUT_SECONDS) -> tuple[bool, str]:
    """1 件だけ軽く確かめる（HEAD・1 回だけ・本文は落とさない・何も書かない）。

    Returns:
        (通ったか, 中身)。取り先が何かしら HTTP で答えたら通った扱い（405・404 などでも通信は
        戻っている。中身の確かめは取り直しの側で今までどおり行う）。False は通信の失敗の時だけ。
        通信以外の例外は通った扱いにして取り直しへ進める（そこで今までどおり error になる）。
    """
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return True, f"HTTP {getattr(resp, 'status', '?')}"
    except urllib.error.HTTPError as e:
        return True, f"HTTP {e.code}"
    except Exception as e:  # noqa: BLE001 — 種類は is_network_error で分ける
        if is_network_error(e):
            return False, str(e)
        return True, f"通信以外の失敗（取り直しで確かめる）: {e}"


def normalize_date_value(value: str) -> Optional[str]:
    """'2026/07/02' や '20260702' を YYYYMMDD 文字列に正規化。解釈不能なら None。"""
    value = value.strip().strip('"')
    if value.isdigit() and len(value) == 8:
        return value
    parts = value.split("/")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        y, mo, d = parts
        if len(y) == 4:
            return f"{int(y):04d}{int(mo):02d}{int(d):02d}"
    return None


def extract_data_date(content: bytes, date_column: str) -> tuple[Optional[str], Optional[str]]:
    """CP932 CSV からヘッダー行（date_column を含む行）を走査で探し、直後のデータ行の値を抽出。

    データセットごとにヘッダー行の位置が異なる（zandaka は1行目、shina/meigara は
    タイトル・注記行を挟んだ数行目）ため、固定行番号ではなく列名一致で探索する。

    Returns:
        (data_date, error_message) のタプル。成功時は (YYYYMMDD文字列, None)。
    """
    try:
        text = content.decode("cp932")
    except UnicodeDecodeError as e:
        return None, f"cp932 decode failed: {e}"

    reader = csv.reader(io.StringIO(text))
    date_col_idx: Optional[int] = None
    for i, row in enumerate(reader):
        if date_column in row:
            date_col_idx = row.index(date_column)
            break
        if i >= HEADER_SCAN_LIMIT:
            break
    if date_col_idx is None:
        return None, f"date column '{date_column}' not found within first {HEADER_SCAN_LIMIT} rows"

    try:
        data_row = next(reader)
    except StopIteration:
        return None, "no data row after header"
    if date_col_idx >= len(data_row):
        return None, f"date column index {date_col_idx} out of range for data row {data_row!r}"

    raw_value = data_row[date_col_idx]
    normalized = normalize_date_value(raw_value)
    if normalized is None:
        return None, f"failed to normalize date value: {raw_value!r}"
    return normalized, None


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_gz_sha256(path: Path) -> str:
    """gzip ファイルを解凍し、解凍後バイト列の sha256 を返す。破損 gzip は EOFError を送出する。"""
    with gzip.open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def safe_gz_sha256(path: Path) -> Optional[str]:
    """read_gz_sha256 のフォールバック版。破損ファイル（truncated gzip 等）で例外が出ても
    処理を止めず None を返す（呼び出し側は None を「ハッシュ不一致」として扱い、新規保存に進む）。"""
    try:
        return read_gz_sha256(path)
    except (OSError, EOFError) as e:
        print(f"WARN: 既存ファイル読込失敗（破損の可能性）: {path} ({e})", file=sys.stderr)
        return None


def latest_dataset_file(dataset_dir: Path) -> Optional[Path]:
    """dataset_dir 内の最新保存ファイルを返す（ファイル名が YYYYMMDD 固定幅なので辞書順ソートで正しく時系列になる）。"""
    if not dataset_dir.exists():
        return None
    files = sorted(dataset_dir.glob("*.csv.gz"))
    return files[-1] if files else None


def write_gz(path: Path, content: bytes) -> None:
    """元バイト列をそのまま gzip 圧縮して保存（文字コード変換はしない）。

    同一ディレクトリの一時ファイルに書いてから os.replace でアトミックに配置する。
    書き込み中のクラッシュ/電源断で truncated な .csv.gz が正規パスに残ることを防ぐ
    （無人 launchd 運用で再生成不可データを扱うため、破損ファイル放置は許容できない）。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.unlink(missing_ok=True)
    with gzip.open(tmp_path, "wb") as f:
        f.write(content)
    os.replace(tmp_path, path)


def save_dataset(dataset_dir: Path, dataset: str, date_str: str, content: bytes, new_hash: str) -> tuple[str, Optional[Path]]:
    """重複判定つきで保存。Returns: (status, saved_path)。

    1. 最新保存ファイルとハッシュ一致 → skipped_dup（週末・祝日の同一内容再配信も正常系としてここで吸収）
    2. 同名（同日付）ファイルが既に存在し、ハッシュも一致 → skipped_dup
    3. 同名ファイルが存在しハッシュが異なる（確報差し替え） → 上書きせず _rN 連番で保存
    4. 該当ファイルなし → 通常保存
    """
    dataset_dir.mkdir(parents=True, exist_ok=True)

    latest = latest_dataset_file(dataset_dir)
    if latest is not None and safe_gz_sha256(latest) == new_hash:
        return "skipped_dup", None

    target = dataset_dir / f"{dataset}_{date_str}.csv.gz"
    if not target.exists():
        write_gz(target, content)
        return "saved", target

    if safe_gz_sha256(target) == new_hash:
        return "skipped_dup", None

    rev = 2
    while True:
        candidate = dataset_dir / f"{dataset}_{date_str}_r{rev}.csv.gz"
        if not candidate.exists():
            write_gz(candidate, content)
            return "saved", candidate
        if safe_gz_sha256(candidate) == new_hash:
            return "skipped_dup", None
        rev += 1


def append_log(record: dict) -> None:
    """archive_log.jsonl に1行追記。書き込み失敗は本処理を止めず警告のみ（監視が本処理を壊さない原則）。"""
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"WARN: archive_log 書き込み失敗: {e}", file=sys.stderr)


def archive_dataset(dataset: str, run_id: str, round_no: int = 0) -> dict:
    """1データセットを取得・保存し、ログレコードを返す（失敗しても他データセットを止めない）。

    round_no: 0=その回の最初の取り込み／1 以上=通信の待ちの後の取り直し（記録に "round" を足す）。
    error の記録には error_kind（network=通信の失敗・other=それ以外）を足す（待つかどうかの判定に使う）。
    """
    cfg = DATASETS[dataset]
    ts = now_jst().isoformat()

    def _log(record: dict) -> dict:
        if round_no:
            record["round"] = round_no
        append_log(record)
        return record

    try:
        content = fetch_with_retry(cfg["url"])
    except Exception as e:
        return _log({
            "run_id": run_id, "ts": ts, "dataset": dataset, "status": "error",
            "data_date": None, "bytes": None, "file": None, "error": str(e),
            "error_kind": "network" if is_network_error(e) else "other",
        })

    new_hash = sha256_bytes(content)
    date_column = cfg["date_column"]
    if date_column is None:
        data_date = now_jst().strftime("%Y%m%d")
        print(f"[{dataset}] WARN: 日付列なし（設計通り・スナップショット系）。実行日 {data_date} を使用", file=sys.stderr)
    else:
        data_date, warn = extract_data_date(content, date_column)
        if data_date is None:
            data_date = now_jst().strftime("%Y%m%d")
            print(f"[{dataset}] WARN: 日付抽出失敗（{warn}）。実行日 {data_date} を使用", file=sys.stderr)

    try:
        status, saved_path = save_dataset(DATA_ROOT / dataset, dataset, data_date, content, new_hash)
    except OSError as e:
        return _log({
            "run_id": run_id, "ts": ts, "dataset": dataset, "status": "error",
            "data_date": data_date, "bytes": None, "file": None, "error": str(e),
            "error_kind": "other",
        })

    return _log({
        "run_id": run_id,
        "ts": ts,
        "dataset": dataset,
        "status": status,
        "data_date": data_date,
        "bytes": len(content),
        "file": str(saved_path.relative_to(PROJECT_ROOT)) if saved_path else None,
        "error": None,
    })


def _read_log_records() -> list[dict]:
    if not LOG_PATH.exists():
        return []
    records: list[dict] = []
    try:
        with open(LOG_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError as e:
        print(f"WARN: archive_log 読み込み失敗: {e}", file=sys.stderr)
    return records


def print_status() -> None:
    """直近実行のサマリーと、データセットごとの保存済みファイル数を表示。"""
    records = _read_log_records()
    if not records:
        print("archive_log.jsonl が存在しないか空です（未実行）")
    else:
        last_run_id = records[-1]["run_id"]
        print(f"直近 run_id: {last_run_id}")
        for r in records:
            if r["run_id"] != last_run_id or r.get("status") == "run_start":
                continue
            if r.get("dataset") is None:  # 通信の待ち（net_wait など）
                print(f"  ({r['status']}) {r['ts']} attempt={r.get('attempt')} error={r.get('error')}")
                continue
            print(
                f"  [{r['dataset']}] {r['ts']} status={r['status']} "
                f"data_date={r['data_date']} file={r['file']} error={r['error']}"
                + (f" round={r['round']}" if r.get("round") else "")
            )

    print()
    print("保存済みファイル数:")
    for dataset in sorted(DATASETS):
        d = DATA_ROOT / dataset
        count = len(list(d.glob("*.csv.gz"))) if d.exists() else 0
        print(f"  {dataset}: {count} 件")


def _log_run_event(run_id: str, status: str, error: Optional[str] = None, **extra) -> None:
    """その回全体の出来事を dataset=None の 1 行で残す（run_start と通信の待ち）。

    点検（kpi_clock_sla.py・check_jsf_gaps.py）は dataset=None の行を数えないので、行を足しても判定は変わらない。
    """
    record = {
        "run_id": run_id, "ts": now_jst().isoformat(), "dataset": None,
        "status": status, "data_date": None, "bytes": None, "file": None, "error": error,
    }
    record.update(extra)
    append_log(record)


def run_round(targets: list[str], run_id: str, round_no: int = 0) -> list[dict]:
    """targets を順に取り込み、記録を返す（round_no は archive_dataset 参照）。"""
    results = []
    for dataset in targets:
        record = archive_dataset(dataset, run_id, round_no)
        results.append(record)
        print(
            f"[{dataset}] status={record['status']} data_date={record['data_date']} "
            f"file={record['file']} error={record['error']}"
            + (f" round={round_no}" if round_no else ""),
            flush=True,
        )
    return results


def failures_all_network(results: list[dict]) -> bool:
    """落ちた（status=error）データセットが 1 つ以上あり、落ちたものが全部通信の失敗か。

    取れたデータセットがあっても True（一部だけ落ちた一時の切れも待つ）。落ちたものに通信以外の失敗
    （404・503・URL の誤り・保存の失敗など）が 1 つでも混ざれば False（今までどおり待たない）。
    """
    failed = [r for r in results if r.get("status") == "error"]
    return bool(failed) and all(r.get("error_kind") == "network" for r in failed)


def _error_summary(results: list[dict]) -> Optional[str]:
    errors = sorted({r["error"] for r in results if r.get("error")})
    return " / ".join(errors) if errors else None


def wait_and_retry(
    run_id: str,
    results: list[dict],
    wait_seconds: float = NET_WAIT_SECONDS,
    max_attempts: int = NET_WAIT_MAX,
) -> list[dict]:
    """落ちたデータセットが全部通信の失敗の時だけ、間を空けて 1 件確かめ、通れば落ちたものだけを取り直す。

    wait_seconds 秒待つ → probe_network で、その時に落ちているもののうち取る順で最初の物（最初の待ちでは
    その回で最初に落ちたもの）の URL を 1 回だけ確かめる → 通れば落ちているものだけを取り直し、結果は
    データセットごとに最新に置き換える（取れたものはもう一度取らない＝取り先への要求を増やさない）。
    取り直しの後もまだ落ちているものが全部通信の失敗なら、残りの回数で待ちを続ける。max_attempts 回で
    打ち切り（net_giveup）、最後の結果をそのまま返す（落ちたものは error のまま・終了コードは main の決まりのまま）。
    取り直しで通信以外の失敗（404 など）に変わったら、そこで待ちをやめる（net_stop・理由と落ちているものの名前つき）。
    落ちたものが無い・通信以外の失敗を含む結果では待たない（results をそのまま返す・行も残さない）。
    """
    results = list(results)
    attempt = 0
    reason = _error_summary(results)
    while failures_all_network(results) and attempt < max_attempts:
        attempt += 1
        failed_idx = [i for i, r in enumerate(results) if r.get("status") == "error"]
        failed = [results[i]["dataset"] for i in failed_idx]
        names = "・".join(failed)
        probe_dataset = failed[0]
        _log_run_event(
            run_id, "net_wait", error=reason,
            attempt=attempt, max_attempts=max_attempts, wait_seconds=wait_seconds, failed=failed,
        )
        print(
            f"[net] {now_jst():%H:%M:%S} 落ちた {len(failed)} 種（{names}）が全部通信の失敗 → {wait_seconds:g} 秒待って "
            f"1 件（{probe_dataset}）だけ確かめる（{attempt}/{max_attempts} 回目）",
            flush=True,
        )
        time.sleep(wait_seconds)
        ok, detail = probe_network(DATASETS[probe_dataset]["url"])
        if not ok:
            reason = detail
            _log_run_event(run_id, "net_probe_fail", error=detail, attempt=attempt)
            print(f"[net] {now_jst():%H:%M:%S} まだ通らない: {detail}", flush=True)
            continue
        _log_run_event(run_id, "net_recovered", attempt=attempt, probe=detail)
        print(f"[net] {now_jst():%H:%M:%S} 通った（{detail}）→ 落ちた {len(failed)} 種（{names}）だけ取り直す", flush=True)
        for i, record in zip(failed_idx, run_round(failed, run_id, attempt)):
            results[i] = record
        reason = _error_summary(results)
    still = [r["dataset"] for r in results if r.get("status") == "error"]
    if attempt and failures_all_network(results):
        _log_run_event(run_id, "net_giveup", error=reason, attempt=attempt, max_attempts=max_attempts, failed=still)
        print(
            f"[net] {now_jst():%H:%M:%S} {attempt} 回待っても通らない → 落ちた {len(still)} 種"
            f"（{'・'.join(still)}）は error のまま終える",
            flush=True,
        )
    elif attempt and still:
        # 取り直しで通信以外の失敗（404 など）に変わった＝待っても直らないので、ここで待ちをやめる
        other = [r for r in results if r.get("status") == "error" and r.get("error_kind") != "network"]
        stop_reason = _error_summary(other)
        _log_run_event(run_id, "net_stop", error=stop_reason, attempt=attempt, max_attempts=max_attempts, failed=still)
        print(
            f"[net] {now_jst():%H:%M:%S} {attempt} 回目の取り直しで {'・'.join(r['dataset'] for r in other)} が"
            f"通信以外の失敗（{stop_reason}）→ 待ちをやめ、落ちた {len(still)} 種（{'・'.join(still)}）は error のまま終える",
            flush=True,
        )
    return results


def _env_number(name: str, default, cast):
    """環境変数を数として読む（空・読めない・負なら既定。試験で待ちを短くする口）。"""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = cast(raw)
    except ValueError:
        print(f"WARN: 環境変数 {name}={raw!r} を数として読めないので既定 {default} を使う", file=sys.stderr)
        return default
    return value if value >= 0 else default


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="日証金 日次データアーカイバ")
    parser.add_argument(
        "--datasets", nargs="+", choices=sorted(DATASETS),
        help="取得対象データセット（省略時は全件）",
    )
    parser.add_argument("--status", action="store_true", help="直近実行サマリーを表示して終了")
    parser.add_argument(
        "--probe", action="store_true",
        help="1 件だけ軽く確かめて（HEAD・1 回・何も書かない）結果を表示して終了（通れば 0・通信の失敗なら 1）",
    )
    parser.add_argument(
        "--net-wait-seconds", type=float,
        default=_env_number("JSF_NET_WAIT_SECONDS", NET_WAIT_SECONDS, float),
        help=f"落ちたデータセットが全部通信の失敗の時の待ちの間（秒・既定 {NET_WAIT_SECONDS}・環境変数 JSF_NET_WAIT_SECONDS）",
    )
    parser.add_argument(
        "--net-wait-max", type=int,
        default=_env_number("JSF_NET_WAIT_MAX", NET_WAIT_MAX, int),
        help=f"その待ちの最大回数（既定 {NET_WAIT_MAX}＝約 1 時間・0 で待たない・環境変数 JSF_NET_WAIT_MAX）",
    )
    args = parser.parse_args(argv)

    if args.status:
        print_status()
        return 0

    targets = args.datasets or sorted(DATASETS)

    if args.probe:
        ok, detail = probe_network(DATASETS[targets[0]]["url"])
        print(f"[probe] {targets[0]} {'通った' if ok else '通信の失敗'}: {detail}")
        return 0 if ok else 1

    run_id = uuid.uuid4().hex
    _log_run_event(run_id, "run_start")

    results = run_round(targets, run_id)
    results = wait_and_retry(
        run_id, results,
        wait_seconds=max(0.0, args.net_wait_seconds),
        max_attempts=max(0, args.net_wait_max),
    )

    if results and all(r["status"] == "error" for r in results):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
