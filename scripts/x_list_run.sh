#!/bin/bash
# 非公開リスト（信頼・投資）を読む便の包み（launchd com.influx.x-list-shinrai / com.influx.x-list-toushi から呼ばれる・
# P-ENV-335 案 2・2026-11-30 新設）。使い方: bash scripts/x_list_run.sh shinrai|toushi
# 流れ: Docker とコンテナを使える状態にする（共通部品）→ リストを読む → 1（読めなかった）の時だけ 5 分後に 1 回打ち直す。
# 終了コードは台本のまま返す: 0＝読めた／1＝2 回とも読めなかった／4＝壁か警告の画面で札を書いた／5＝札があって何もしなかった
# 4・5 は打ち直さない（@twittora_ の回数を倍にしない・守りの札は人が外す＝scripts/x_guard.py --resume）。
set -u

LIST="${1:-}"
case "$LIST" in
  shinrai) LABEL="信頼" ;;
  toushi)  LABEL="投資" ;;
  *) echo "使い方: $0 shinrai|toushi" >&2; exit 2 ;;
esac
READ_CMD=${READ_CMD:-"docker exec xstock-vnc python3 /app/scripts/x_list_reader.py --list $LIST"}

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

$READ_CMD
rc=$?
if [ "$rc" -eq 1 ]; then
  echo "リスト「${LABEL}」を読めなかった(rc=${rc})。5分待って1回だけ打ち直す..."
  sleep "${RETRY_SLEEP_SEC:-300}"
  $READ_CMD
  rc=$?
fi
if [ "$rc" -ne 0 ]; then
  echo "ERROR: リスト「${LABEL}」(rc=${rc}・1=2回とも読めなかった・4=壁か警告の画面・5=守りの札)" >&2
  x_list_notify "rc=${rc}（1=2回とも読めなかった・4=壁か警告の画面で止めた・5=守りの札で何もしなかった）"
fi
exit "$rc"
