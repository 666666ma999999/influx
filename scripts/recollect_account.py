#!/usr/bin/env python3
"""単一アカウントの中立全収集ランナー（Batch1 T2・第17R事前登録）。

目的: signals(Grok抽出)由来の候補を、選別バイアスなく全投稿（分母込み）で採り直し、
influencer_candidate_score.py で再採点するための収集器。min_faves フィルタは掛けない
（＝噴かなかった言及も含む完全な発射台帳を作る＝敵対レビューA1/B1の要求）。

Canonical 再利用: collector.x_collector.SafeXCollector（cookieベース・自動ログインなし）。
実行（xstock-vnc・DISPLAY=:99 必須）:
  docker exec -e DISPLAY=:99 xstock-vnc python3 /app/scripts/recollect_account.py \
      --account fxnia_kabu --since 2025-08-01 --until 2026-07-24 --max-scrolls 200

出力: data/influencer_candidates/recollect/<account>.json（posts[].{account,date,text}・採点器入力形式）。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from collector.x_collector import SafeXCollector  # noqa: E402  Canonical収集器
from collector import x_account_guard as guard  # noqa: E402  @twittora_ を守る止め（P-ENV-335 §9）
from collector.x_run_record import RunRecord  # noqa: E402  全部の便の 1 行の記録（P-ENV-335 §6）


def iso_to_ymd(s: str) -> str | None:
    if not s:
        return None
    s = s.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z",
                "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s.replace("Z", "+0000") if fmt.endswith("%z") else s, fmt)
            return dt.strftime("%Y%m%d")
        except ValueError:
            continue
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--account", required=True, help="収集対象の username（@なし）")
    ap.add_argument("--since", default=None, help="YYYY-MM-DD（窓開始）")
    ap.add_argument("--until", default=None, help="YYYY-MM-DD（窓終了）")
    ap.add_argument("--max-scrolls", type=int, default=200)
    ap.add_argument("--via", choices=("search", "profile"), default="search",
                    help="search=from:検索（既定）/ profile=プロフィール直読み"
                         "（検索インデックスから除外されたアカウント用。"
                         "2026-07-28 ShinjukuSokai: from:検索0件・プロフィール直読み17件で判明）")
    ap.add_argument("--profile", default="x_profiles/maaaki")
    ap.add_argument("--stop-after-empty", type=int, default=5)
    ap.add_argument("--output-dir", default="data/influencer_candidates/recollect")
    args = ap.parse_args()

    acc = args.account.lstrip("@")
    # 成熟バッファ: 20営業日先のリターンが確定していない直近投稿は採点不能なので、
    # until 未指定なら「35暦日前」を既定にする（高頻度アカウントが最新順検索で直近だけ
    # 集めて全censoredになるのを防ぐ・2026-07-24 kazzn_blog実測で判明）。
    from datetime import datetime as _dt, timedelta as _td
    until = args.until or (_dt.now() - _td(days=35)).strftime("%Y-%m-%d")
    # min_faves なし＝完全な分母。窓は任意。
    parts = [f"from:{acc}"]
    if args.since:
        parts.append(f"since:{args.since}")
    parts.append(f"until:{until}")
    query = " ".join(parts)
    if args.via == "profile":
        url = f"https://x.com/{acc}"
        query = f"profile:{acc} [{args.since or ''}..{until})"
    else:
        url = f"https://x.com/search?q={quote(query)}&src=typed_query&f=live"

    print(f"[recollect] account=@{acc} query='{query}'")
    print(f"[recollect] profile={args.profile} max_scrolls={args.max_scrolls}")

    rec = RunRecord("recollect_account", youto=5, michi="C", yotei=1, target=acc)
    rec.install_atexit()
    guard.assert_not_stopped("recollect_account", rec)
    collector = SafeXCollector(profile_path=args.profile)
    res = collector.collect(url, max_scrolls=args.max_scrolls,
                            group_name=f"recollect:{acc}", stop_after_empty=args.stop_after_empty)

    # from:<account> 検索は本人の投稿のみを返すため、username での除外はしない。
    # （表示名に "@" を含むアカウントは collector の username 抽出が誤るため gate しない。
    #  混入した引用元カード等は account=acc とみなす＝from: の著者保証を信頼する。2026-07-24 修正）
    # profile モードは本人以外（RT元カード等）が混入するため、tweet URL の
    # /<acc>/status/ 照合で本人投稿だけ残し、since/until 窓もここで適用する
    # （プロフィールページには検索窓が無いため・until は search と同じ排他側）。
    since_ymd = (args.since or "").replace("-", "") or None
    until_ymd = until.replace("-", "")
    posts = []
    for t in res.tweets:
        date = iso_to_ymd(t.get("posted_at") or t.get("collected_at"))
        text = (t.get("text") or "").replace("\n", " ").strip()
        if not (date and text):
            continue
        if args.via == "profile":
            turl = (t.get("url") or "").lower()
            if f"/{acc.lower()}/status/" not in turl:
                continue
            if since_ymd and date < since_ymd:
                continue
            if date >= until_ymd:
                continue
        # url は続きスレッド・画像の個別取得に使う（2026-08-29 追加・無い時は省略＝旧スキーマ互換）
        post = {"account": acc, "date": date, "text": text}
        if t.get("url"):
            post["url"] = t["url"]
        posts.append(post)

    out_dir = ROOT / args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{acc}.json"
    payload = {
        "_note": f"@{acc} 中立全収集（min_faves無し=分母込み・第17R Batch1 T2）。"
                 f"cookie={args.profile}・自動ログインなし。status={res.status}。",
        "_schema": "posts[].{account, date(YYYYMMDD), text, url?}",
        "_collection": {"query": query, "status": res.status,
                        "raw_collected": len(res.tweets), "own_posts": len(posts),
                        "max_scrolls": args.max_scrolls, "error": res.error_message or None},
        "posts": posts,
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[recollect] status={res.status} raw={len(res.tweets)} own={len(posts)} -> {out.relative_to(ROOT)}")
    if res.status == "success":
        # 0 件は「本当に 0 件」と確かめていない＝不明（監査 ②-1: okasira は 2 週 0 件でも成功だった）
        rec.ok(acc, len(posts), zero_confirmed=False)
    else:
        rec.fail(acc, f"{res.status}: {res.error_type or ''} {(res.error_message or '')[:80]}".strip())
        if (res.error_type or "").startswith("guard_") and res.error_type != "guard_stop":
            rec.guard = res.error_type[len("guard_"):]
    return rec.finish(0 if res.status == "success" else 2)


if __name__ == "__main__":
    sys.exit(main())
