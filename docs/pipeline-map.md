# influx pipeline-map（配管図）

> 役割: **「何が・いつ動いて・どこに出るか」だけ**を持つ。機能の境界・道具の一覧は
> `influx-architecture.md`（X収集基盤）と `influx-stock-algo-architecture.md`（株アルゴ研究）が正本で、
> ここには書かない。**本数・時刻・入口の表は機械生成**（`~/.claude/scripts/gen_pipeline_map.py`）＝手で書き足さない。
> 人が書くのは §2 の系統分け・§3 の依存・§4 の落とし穴だけ。
> 2026-08-14 新設（グローバル運用ルール タスクE・定期実行5本以上のため必須）。**本数はここに書かない**＝§1 の機械生成表と `ls config/launchd/*.plist` / `launchctl list | grep com.influx` が正本。last_verified: 2026-09-14（機械生成ブロックを再生成し `--check` [OK]）

## 1. スケジュール（機械生成・手で編集しない）

<!-- 再生成: /usr/bin/python3 ~/.claude/scripts/gen_pipeline_map.py ~/Desktop/biz/influx
     ズレ確認: 同コマンド + --check（rc=3 でズレ）
     旧: influx-stock-algo-architecture.md §4-1 の手書き表（2026-08-14 に本ブロックへ移設・向こうはポインタ1行に） -->

<!-- AUTOGEN:start(schedule) -->
<!-- このブロックは scripts/gen_pipeline_map.py が上書きします（手で編集しない）。件数 22・生成元= git ls-files の plist / workflows -->

| ジョブ（Label / workflow） | いつ動くか | 入口 | 定義ファイル |
|---|---|---|---|
| com.influx.edinet-tob | 月曜 18:45／火曜 18:45／水曜 18:45／木曜 18:45／金曜 18:45 | `exec /usr/bin/python3 ~/Desktop/biz/influx/scripts/edinet_fetch.py --dataset documents_all` | `config/launchd/com.influx.edinet-tob.plist` |
| com.influx.flea-panel | 毎日 21:40 | `bash ~/Desktop/biz/influx/scripts/flea_panel_run.sh` | `config/launchd/com.influx.flea-panel.plist` |
| com.influx.fxnia-forward | 月曜 10:30 | `exec ~/Desktop/biz/influx/scripts/fxnia_forward_launchd.sh` | `config/launchd/com.influx.fxnia-forward.plist` |
| com.influx.jsf-archive | 月曜 12:30／月曜 19:30／火曜 12:30／火曜 19:30／水曜 12:30／水曜 19:30／木曜 12:30／木曜 19:30／金曜 12:30／金曜 19:30 | `exec /usr/bin/python3 ~/Desktop/biz/influx/scripts/jsf_daily_archive.py` | `config/launchd/com.influx.jsf-archive.plist` |
| com.influx.kpi-clock-sla | 月曜 08:45／火曜 08:45／水曜 08:45／木曜 08:45／金曜 08:45 | `exec /usr/bin/python3 ~/Desktop/biz/influx/scripts/kpi_clock_sla.py` | `config/launchd/com.influx.kpi-clock-sla.plist` |
| com.influx.kpi-loop-weekly | 月曜 09:41 | `~/.claude/scripts/vault-prompt-runner.sh "~/Desktop/biz/influx/prompts/scheduled/kpi-loop- …（全文は定義ファイル）` | `config/launchd/com.influx.kpi-loop-weekly.plist` |
| com.influx.news-shock-probe | 2時間ごと | `bash ~/Desktop/biz/influx/scripts/news_shock_probe_run.sh` | `config/launchd/com.influx.news-shock-probe.plist` |
| com.influx.news-shock | 毎日 07:20／毎日 19:00 | `bash ~/Desktop/biz/influx/scripts/news_shock_run.sh` | `config/launchd/com.influx.news-shock.plist` |
| com.influx.okasira-forward | 月曜 11:15 | `exec ~/Desktop/biz/influx/scripts/fxnia_forward_launchd.sh` | `config/launchd/com.influx.okasira-forward.plist` |
| com.influx.paper-screen | 月曜 07:30／火曜 07:30／水曜 07:30／木曜 07:30／金曜 07:30 | `exec /usr/bin/python3 ~/Desktop/biz/influx/scripts/daily_screen.py` | `config/launchd/com.influx.paper-screen.plist` |
| com.influx.price-discover | 日曜 10:40／水曜 10:40 | `bash ~/Desktop/biz/influx/scripts/price_discover_run.sh` | `config/launchd/com.influx.price-discover.plist` |
| com.influx.price-universe | 月曜 11:00／火曜 11:00／水曜 11:00／木曜 11:00／金曜 11:00 | `bash ~/Desktop/biz/influx/scripts/price_universe_run.sh` | `config/launchd/com.influx.price-universe.plist` |
| com.influx.price-watch | 毎日 22:10 | `bash ~/Desktop/biz/influx/scripts/xprice_watch_run.sh` | `config/launchd/com.influx.price-watch.plist` |
| com.influx.research-weekly | 土曜 09:00 | `exec ~/Desktop/biz/influx/scripts/research_weekly_launchd.sh` | `config/launchd/com.influx.research-weekly.plist` |
| com.influx.sedori-trend | 月曜 09:00 | `bash ~/Desktop/biz/influx/scripts/sedori_trend_run.sh` | `config/launchd/com.influx.sedori-trend.plist` |
| com.influx.tob-forward | 毎日 07:15 | `exec ~/Desktop/biz/influx/scripts/tob_forward_launchd.sh` | `config/launchd/com.influx.tob-forward.plist` |
| com.influx.tob-monthly | 毎月1日 07:30／毎月2日 07:30／毎月3日 07:30／毎月4日 07:30／毎月5日 07:30／毎月6日 07:30／毎月7日 07:30／毎月8日 07:30／毎月9日 07:30／毎月10日 07:30 | `exec /usr/bin/python3 ~/Desktop/biz/influx/scripts/kpi_tob_candidate_score.py --forward -- …（全文は定義ファイル）` | `config/launchd/com.influx.tob-monthly.plist` |
| com.influx.us-watchlist | 火曜 10:30 | `exec "$HOME/Desktop/biz/influx/scripts/us_watchlist_launchd.sh"` | `config/launchd/com.influx.us-watchlist.plist` |
| com.influx.wiki-pv-watch | 火曜 09:30 | `bash ~/Desktop/biz/influx/scripts/wiki_pv_watch_run.sh` | `config/launchd/com.influx.wiki-pv-watch.plist` |
| com.influx.x-list-shinrai | 毎日 12:20／毎日 19:40 | `bash ~/Desktop/biz/influx/scripts/x_list_run.sh shinrai` | `config/launchd/com.influx.x-list-shinrai.plist` |
| com.influx.x-list-toushi | 毎日 06:50 | `bash ~/Desktop/biz/influx/scripts/x_list_run.sh toushi` | `config/launchd/com.influx.x-list-toushi.plist` |
| （cron）crontab.txt | cron `30 6 * * 1` | `cd ~/Desktop/biz/influx && /usr/bin/env python3 scripts/check_inactive_accounts.py >> outp …（全文は定義ファイル）` | `scripts/scheduler/crontab.txt` |

<!-- AUTOGEN:end(schedule) -->

## 2. 系統分け（人が書く・どっちの機能マップの配管か）

| 系統 | ジョブ | 機能マップ（正本） |
|---|---|---|
| **株アルゴ研究** | `paper-screen` / `tob-forward` / `tob-monthly` / `edinet-tob` / `jsf-archive` / `kpi-clock-sla` / `kpi-loop-weekly` / `price-universe` / `price-watch` / `price-discover`（発見器＝X→新商品名の候補キュー・日曜・水曜 10:40〔2026-10-04 P-INF-29 で週 2 便〕・2026-08-30 再稼働 B-2） / `fxnia-forward` / `okasira-forward`（同スクリプト共用・2026-08-29 P-INF-07・**2026-11-30 停止**＝アカウントが無くなった・launchd から外し済み・repo の plist は記録として残す） / `research-weekly`（凍結34アカウントの週次勝率リサーチ＝収集→抽出→取込→採点を無人で1周・2026-09-12 に P3 仕様へ・09-13 ロード） | `influx-stock-algo-architecture.md` |
| **X収集基盤** | `us-watchlist`（インフルエンサー投稿の週次収集・**2026-08-29 に株アルゴ側から移動**＝実体は `recollect_account.py` による X 収集で、保存先も `data/influencer_candidates/`）／`sedori-trend`（語の収集系）／`x-list-shinrai`・`x-list-toushi`（X の非公開リスト「信頼」1 日 2 回・「投資」1 日 1 回を読む・2026-11-30 plist 作成・**未登録**＝読み込みはオーナー・P-ENV-335 案 2）／※ `xbuzz-*` は **claude-env 側の launchd から influx のスクリプトを叩く**（定義は `~/.claude/launchd/`） | `influx-architecture.md` |

## 3. 依存と順序（人が書く）

- **寄付前の 07:15 `tob-forward` が唯一のエントリー機会**（ここを落とすとその日は張れない）。07:30 `paper-screen` はその後。
- `price-universe`（月〜金 11:00・2026-10-03 に週次→平日日次）で対象銘柄の母集団を作り、日次の `price-watch`（22:10）が追いかける＝**母集団が先・観測が後**。
- `kpi-clock-sla`（平日 08:45）は**粗い死活監視**であって、データ網羅の証明ではない（両者を混同しない）。
- `xbuzz-*`（X の収集・追跡）は **claude-env の配管図**が持つ。実行スクリプトだけ influx にある＝**定義と実体が別 repo**。

## 4. 落とし穴（実測・人が書く）

- **定義の置き場が2種**: `config/launchd/`（plist・本数は `ls config/launchd/*.plist | wc -l` で引く）・`scripts/scheduler/crontab.txt`（Linux/Docker 用の雛形・Mac では動かない）。※ `scripts/scheduler/` の plist は 2026-08-29 に旧 daily_pipeline を退役して 0 本になった。探すときは両方見る。
- **repo にある定義と、実際に動いている本数は一致しない**。未ロードは `kpi-loop-weekly` / `tob-monthly` の2本（2026-08-29 に4本を照合→ `edinet-tob` は 09-11 にロード済みと判明・`research-weekly` は 2026-09-13 にロード）。
  **この表は repo 側の定義を数える**（マシン非依存）ので、稼働数は `launchctl list | grep com.influx` で引く（数を書かない）。
- **plist のコメントに `--` を書くと XML として壊れ、機械が読めなくなる**。`com.influx.tob-monthly.plist` が
  この状態だった（2026-08-14 修理済み）。コメントでオプションを書くときは `- -` と離す。
- 平日指定は `Weekday` の並記（月〜金の5エントリ）で表現されている＝表では「月曜…／火曜…」と並ぶ。
- **X の便（@twittora_ の合鍵で開く物）の終了コード**（2026-11-29 P-ENV-335）: 0=成功・1=1 本も取れなかった・3=一部の失敗・4=ログイン壁か警告の画面（守りの札 `data/x_guard/STOP.json` を書く）・5=札があって何もしなかった・20=ブックマークの合鍵切れ。**包み（`*_run.sh`）が 5 分後に打ち直すのは 1 だけ**（3・4・5 を打ち直すと @twittora_ の回数が倍になる）。札を外すのは人だけ＝`/usr/bin/python3 scripts/x_guard.py --resume`。便ごとの 1 行の記録は `data/x_runs/run_log.jsonl`、便の予定の表は `configs/x_run_schedule.json`（`scripts/x_youto_report.py --check-schedule` で plist と照らす）。

## 5. 関連正本

| 情報 | 正本 |
|---|---|
| 機能の境界・道具（X収集基盤） | `influx-architecture.md`（本ファイルと一緒に毎セッション自動注入） |
| 機能の境界・道具（株アルゴ研究） | `influx-stock-algo-architecture.md`（工程の本数は書かない＝向こうの §4 が正本） |
| 前向きレーンの台帳・事前登録 | 同上 §4-2 と `tasks/*_preregister.md` |
| 運用ルール（誰がいつ直すか） | `~/.claude/rules/05-plan-task-md.md` §architecture |

## 6. 未反映（対のファイルからの宿題・機械が積む/人が消す）
- 2026-09-11 棚卸し実測: §4 の未ロード4本は3本（`edinet-tob` はロード済み・未ロードは kpi-loop-weekly／research-weekly／tob-monthly）。
- 2026-09-13: `research-weekly` をロード（P-INF-14 裁定 A・オーナー `launchctl load`・`launchctl list` 実測）。§4 の未ロードは kpi-loop-weekly／tob-monthly の2本に減った。初回無人実行 2026-09-19 土 9:00 の結果で S5 判定（`~/Library/Logs/influx-research-weekly.log`）。`us_price_fetch.py` はどの plist からも呼ばれていない（米国株価の日次取得は定期未配線）

- 該当なし
