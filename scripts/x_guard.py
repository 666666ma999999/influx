#!/usr/bin/env python3
"""@twittora_ を守る止めの札を見る・外す（P-ENV-335 企画 §9・2026-11-29）.

  python3 scripts/x_guard.py            # 今の状態（止まっているか・理由・続けて転送の数）
  python3 scripts/x_guard.py --resume   # 札を外す（オーナーが X の画面を自分で確かめた後だけ。札は消さず名前を替えて残す）

AI はこの --resume を打たない（再開は人が決める＝企画 §9）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from collector import x_account_guard as g  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--resume", action="store_true", help="札を外す（オーナーだけ）")
    args = ap.parse_args()
    if args.resume:
        kept = g.resume("owner")
        print(f"札を外した（控え: {kept}）" if kept else "札は無い（止まっていない）")
        return 0
    st = g.read_stop()
    streak = {}
    try:
        streak = json.loads(g.streak_path().read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pass
    if st:
        print(f"止まっている: {st.get('kind_ja') or st.get('kind')}（{st.get('at')}・{st.get('script')}）")
        print(f"  URL: {st.get('url') or '-'}")
        print("  再開: X の画面を自分で開いて確かめてから `python3 scripts/x_guard.py --resume`")
        return 1
    print(f"動いている（ログイン画面への転送の続けて数 {streak.get('count', 0)}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
