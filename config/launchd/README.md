# launchd ジョブ一覧（新規作成・2026-07-11 監査O-4）

このディレクトリの3つのplistの現況を記録する（監査O-4: 「research-weekly.plistが未インストールのまま意図不明で放置」への対応。設置場所自体は`~/Library/LaunchAgents/`へのシンボリックリンク/コピーが必要で、このディレクトリのファイルは正本）。

| plist | 状態（2026-07-11実測: `launchctl list \| grep com.influx`） | スケジュール | 実行内容 |
|---|---|---|---|
| `com.influx.jsf-archive.plist` | **稼働中**（`launchctl list`に登録あり） | 月〜金 12:30/19:30 JST（計10回/週） | `scripts/jsf_daily_archive.py`（日証金の日次アーカイブ蓄積。§7-I I3で言及の日次データ収集元） |
| `com.influx.paper-screen.plist` | **稼働中**（`launchctl list`に登録あり） | 月〜金 7:30 JST | `scripts/daily_screen.py`（毎朝スクリーニング・ペーパートレード観察） |
| `com.influx.research-weekly.plist` | **稼働中**（2026-09-13 オーナー `launchctl load`・`launchctl list` に `-	0	com.influx.research-weekly` を実測。P-INF-14 裁定 A・改修 commit 5dd3a19〜bf4dd96・初回無人実行は 2026-09-19 土 9:00 予定） | 土曜 9:00 JST | `scripts/research_weekly_launchd.sh`（凍結34 research_accounts を収集→`winrate_worklist`→`claude -p`（prompt v2・道具無効・購読内）→`winrate_ingest`→`winrate_score`。fail-closed: Cookie 失効／投稿0件≥17口座／各段 rc≠0 で停止＋Mac通知。1周 約2時間・計画= `tasks/research_weekly_p3_unattended.md`） |
| `com.influx.price-watch.plist` | **稼働中**（2026-07-26 登録） | 毎日 22:10 JST | `scripts/xprice_watch_run.sh`（X値上がり検出: 固定30クエリ日次収集→zスコア判定→検知時Mac通知。台帳 `data/x_price_watch/ledger.jsonl`） |
| `com.influx.okasira-forward.plist` | **止める**（2026-11-30 オーナー「外す」＝アカウントが無くなり 11/16・11/23 とも 0 件。同日オーナーが `launchctl bootout`・plist は `.stopped-20261130` に改名して残す。2026-08-30 から稼働していた・P-INF-07） | 毎週月曜 11:15 JST（fxnia の後） | `scripts/fxnia_forward_launchd.sh` を `FWD_ACCOUNT=okasira_kanki FWD_START=20260830 FWD_LABEL=okasira` で起動（同スクリプト共用・コピーなし）。出力 `data/influencer_candidates/forward/okasira_kanki.json`・`output/influencer_candidates/okasira_forward/`・台帳 `okasira_forward_ledger.tsv` |
| `com.influx.wiki-pv-watch.plist` | **稼働中・初便前**（2026-10-10 21:25 オーナーが masa-2 で `cp`→`launchctl bootstrap`・`launchctl list` に `-	0	com.influx.wiki-pv-watch`・`launchctl print` runs=0 を実測・commit a2c5e83・初便 2026-10-13 火 09:30・P-INF-43 b） | 毎週火曜 09:30 JST | `scripts/wiki_pv_watch_run.sh`（Wikipedia 閲覧数の週次見張り 50 題名→台帳 `data/wiki_pv_watch/ledger.jsonl`→続けて `presign_forward_eval.py` の 60 日採点〔fail-soft〕。RSS presign 便は `com.influx.news-shock` 日次便の末尾に同居＝plist 追加なし。事前登録= `tasks/shortage_presign_forward.md`） |
| `com.influx.x-list-shinrai.plist` | **稼働中**（2026-11-30 作成・同日オーナーが `launchctl bootstrap`・`launchctl list` で確認。P-ENV-335 案 2） | 毎日 12:20・19:40 JST | `scripts/x_list_run.sh shinrai`（X の非公開リスト「信頼」を読む→`output/x_lists/shinrai/`。打ち直しは終了 1 の時だけ・4 と 5〈壁か警告・守りの札〉は打ち直さず知らせる。ログ `~/.claude/state/x-list-shinrai.{out,err}.log`） |
| `com.influx.x-list-toushi.plist` | **稼働中**（同上） | 毎日 06:50 JST（8:00 の AI日報の前） | `scripts/x_list_run.sh toushi`（リスト「投資」→`output/x_lists/toushi/`・銘柄の印と理由の語がある投稿を `signals-<日付>.jsonl` に） |

## `com.influx.research-weekly` が未インストールだった理由（〜2026-09-12・P3 解除済み）

> **2026-09-12**: 下記の P3 は P-INF-14 オーナー裁定 A で実施に転じた（spec §3/F6 に注記済み）。以下は当時の経緯の記録。

`docs/influencer-winrate-spec.md` の非ゴール（§3）およびF6運用トリガーで、本フェーズ(P1)は
**ユーザーが週1回「インフルエンサー週次回して」と明示的に言うセッション内実行が正式**と定義されている。
完全無人化（launchd化）はF6で **P3（任意・後日）** と位置づけられており、P1受入完了時点では
意図的にスコープ外としている。plistファイル自体は将来のP3判断のためにリポジトリへ用意してあるが、
**ユーザーがP3実施を決定するまでインストール（`launchctl load`）しない**。

P3実施を決定した場合は、このREADMEの本行を「稼働中」に更新し、影響ファイル（`docs/influencer-winrate-spec.md`
§9 Phase分解のP3欄）とあわせて同一セッション内で更新すること（`rules/41-vault-project-structure.md`
同期義務に準拠）。

## 運用メモ

- `launchctl list | grep com.influx` で3ジョブの現況を随時確認できる（ロード済みならラベルが表示される）
- ログ出力先はいずれも `~/Library/Logs/influx-<name>.log`
- plist正本は本ディレクトリ（`config/launchd/`）。実際にlaunchdへ登録する際は`~/Library/LaunchAgents/`へ配置してから`launchctl load`する

## com.influx.price-universe（週次B2B価格チェッカー）

- **毎週月曜 8:30** に `scripts/price_universe_run.sh` を実行（34系列の価格取得＋発火判定）
- 設置: `cp config/launchd/com.influx.price-universe.plist ~/Library/LaunchAgents/` →
  `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.influx.price-universe.plist`
- ログ: `~/.claude/state/price-universe.{out,err}.log`

**2026-07-29 の事故**: `launchctl load` でその場のパスから読み込んだだけで
`~/Library/LaunchAgents/` に置いていなかったため、**登録が消えていた**
（`launchctl list` にヒット0・plist も不在）。日次の `com.influx.price-watch` は
正しく `~/Library/LaunchAgents/` にあったため生き残っていた。
→ **plist は必ず `~/Library/LaunchAgents/` に置いてから bootstrap すること。**

## xstock-vnc コンテナの扱い（常駐させない）

X の収集は `xstock-vnc` コンテナが必要だが、**restart ポリシーは意図的に `no` のまま**にしている。
実測でメモリ **1.79GiB** を占有するため、日次の数分のために常時2GB近くを使うのは割に合わない。

代わりに `scripts/xprice_watch_run.sh` が**実行時にコンテナが無ければ自分で起こす**
（最大120秒待機＋Xvfb立ち上げに15秒）。2026-07-27 と 07-29 の2回コンテナが消え、
22:10 の自動実行が `ERROR: xstock-vnc コンテナが稼働していない` で失敗した実害への対策。

常駐させたくなった場合は `docker-compose.vnc.yml` に `restart: unless-stopped` を1行足すだけ。
