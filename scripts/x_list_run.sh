#!/bin/bash
# 非公開リスト（信頼・投資）を読む便の包み（launchd com.influx.x-list-shinrai / com.influx.x-list-toushi から呼ばれる・
# P-ENV-335 案 2・2026-11-30 新設）。使い方: bash scripts/x_list_run.sh shinrai|toushi
# 流れ: Docker とコンテナを使える状態にする（共通部品）→ リストを読む → 1（読めなかった）の時だけ 5 分後に 1 回打ち直す。
# 終了コードは台本のまま返す: 0＝読めた／1＝2 回とも読めなかった／4＝壁か警告の画面で札を書いた／5＝札があって何もしなかった
#   124・137＝時間の上限（READ_TIMEOUT_SEC・既定 900 秒）で止めた。2026-11-30 の信頼の 1 回目の試しは、描画の部分が落ちた後
#   29 分待ち続けた（中断の合図も効かなかった）＝台本の中では止められないので、箱の中の timeout で外から止める
# 4・5 は打ち直さない（@twittora_ の回数を倍にしない・守りの札は人が外す＝scripts/x_guard.py --resume）。
set -u

LIST="${1:-}"
case "$LIST" in
  shinrai) LABEL="信頼"; YOUTO=2 ;;
  toushi)  LABEL="投資"; YOUTO=5 ;;
  *) echo "使い方: $0 shinrai|toushi" >&2; exit 2 ;;
esac
INFLUX="$(cd "$(dirname "$0")/.." && pwd)"
RUN_LOG="${X_RUN_LOG:-$INFLUX/data/x_runs/run_log.jsonl}"
READ_TIMEOUT_SEC=${READ_TIMEOUT_SEC:-900}
READ_CMD=${READ_CMD:-"docker exec xstock-vnc timeout -k 30 $READ_TIMEOUT_SEC python3 /app/scripts/x_list_reader.py --list $LIST"}

x_list_notify() {
  local msg
  msg=$(printf '%s' "$1" | tr -d '"\\')
  osascript -e "display notification \"${msg}\" with title \"X リスト「${LABEL}」 失敗\"" 2>/dev/null || true
}

# Docker の待ちとコンテナの起こしは共通部品だけで行う（ここに手書きしない＝lib/xstock_vnc.sh 冒頭の 2026-08-11 の実害）
if [ -z "${XSTOCK_SKIP_ENSURE:-}" ]; then
  XSTOCK_NOTIFY_TITLE="X リスト「${LABEL}」 失敗"
  . "$(dirname "$0")/lib/xstock_vnc.sh"
  xstock_ensure_ready || exit 1
fi

# 1 回読む。時間の上限で止めた（124・137）のに台本の 1 行が無い時は、包みが失敗の 1 行を足す
# （止められた台本は 1 行を書けない＝AI日報に「失敗」が出ないまま緑になるのを防ぐ・2026-11-30 Codex 読み直し）
read_once() {
  local n0 n1
  n0=0; [ -f "$RUN_LOG" ] && n0=$(wc -l < "$RUN_LOG" | tr -d ' ')
  $READ_CMD
  rc=$?
  if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then
    n1=0; [ -f "$RUN_LOG" ] && n1=$(wc -l < "$RUN_LOG" | tr -d ' ')
    if ! tail -n "$((n1 - n0))" "$RUN_LOG" 2>/dev/null | grep -q "\"script\": \"x_list_reader\", \"target\": \"${LIST}\""; then
      X_RUN_LOG="$RUN_LOG" /usr/bin/python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); from collector.x_run_record import RunRecord as R; r = R("x_list_reader", youto=int(sys.argv[3]), michi="C", yotei=1, kind="atarashii", target=sys.argv[2]); r.fail(sys.argv[2], "timeout_" + sys.argv[4] + "s_rc" + sys.argv[5]); r.finish(int(sys.argv[5]), "failed")' \
        "$INFLUX" "$LIST" "$YOUTO" "$READ_TIMEOUT_SEC" "$rc" || echo "警告: 時間切れの 1 行を書けなかった" >&2
    fi
  fi
}

read_once
if [ "$rc" -eq 1 ]; then
  echo "リスト「${LABEL}」を読めなかった(rc=${rc})。5分待って1回だけ打ち直す..."
  sleep "${RETRY_SLEEP_SEC:-300}"
  read_once
fi
if [ "$rc" -ne 0 ]; then
  echo "ERROR: リスト「${LABEL}」(rc=${rc}・1=2回とも読めなかった・4=壁か警告の画面・5=守りの札・124か137=${READ_TIMEOUT_SEC}秒の上限で止めた)" >&2
  x_list_notify "rc=${rc}（1=2回とも読めなかった・4=壁か警告で止めた・5=札で何もしなかった・124/137=時間切れ）"
fi
exit "$rc"
