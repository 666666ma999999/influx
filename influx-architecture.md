---
project: influx
type: architecture
artifact_role: repo-canonical
owners: MASA
last_verified: 2026-09-14
点検 2026-09-14: 実体 203 本・変更 27 本・直した行 4
pipeline_map: docs/pipeline-map.md
sensitivity: mixed
pair:
  - scripts
  - configs
  - docker
architecture_version: 1
---

# influx architecture（機能マップ）

> influx が「いま実在する機能・道具・データの流れ」を1枚で説明する repo 正本。
> ⚠️ **influx は2系統が同居**する: **①株アルゴ研究（repo の約8割・別事業）** と **②X収集基盤（本書の対象）**。
> 本書は **②X収集基盤**の機能マップ。株アルゴ側は別途 `influx-stock-algo` として扱う（2026-08-08 オーナー裁定で2系統分割）。
> 目的/成功基準→ plan.md／現在地→ tasks/・司令塔／詳細は各スクリプト。ここは境界・I/O・道具・索引のみ。
> **2026-08-14 の確認範囲**: §4 の9工程が指すスクリプト9本の実在・launchd 4本の定義・自前スキル2本の置き場・フォロワー計測の配線を実測（機能の中身の正しさは未検証＝§8）。
> 初版の出自: make_article の理解ドキュメント（2026-08-08・調査報告）を現行 repo で再確認して再構成（移送でない）。⚠️ **その出自ファイルは現存しない**（`output/x-collection/` ごと不在・`output/` は git 非追跡＝復元不可・2026-08-29 実測）。§3 の「出所」列は**現行 scripts での照合**が根拠。

## 1. 責務と非責務（最初に固定）

- **持つ**: X収集基盤の機能境界・repo をまたぐ I/O・使っている道具の一覧・既存正本への索引
- **持たない**（リンクで指す）: 株アルゴ研究の一切（別系統）／目的・成功基準（→ plan.md）／収集クエリの中身（→ `scripts/grok_collect_twittora.py` DEFAULT_QUERIES が正本）／群をまたぐ配線の詳細（→ vault `02_Ai/x-buzz/notes/x-buzz-architecture.md`）

### AI の Read / Write / Skip（vault-map）

| 区分 | 対象（パス・パターン） | 備考（なぜ） |
|---|---|---|
| **Read** | `plan.md` / 本ファイル / `scripts/` の X収集系（下表§4） / `configs/x_watchlist.json` | 作業開始時にまず読む |
| **Write** | `scripts/`（X収集系の改修）/ 本ファイル§7 未反映キュー / `configs/x_watchlist.json` | 収集ロジックと設定 |
| **Skip** | `x_profiles/`（Cookie=秘密・値を読まない）/ `output/`（巨大な生成物）/ 株アルゴ系 tasks・scripts（別系統）/ `_tmp_*.py`（使い捨て） | 秘密・巨大・別事業・一時物 |
| **Rules** | Cookie 値は絶対に転記しない ／ 収集クエリの正本は DEFAULT_QUERIES（本書は索引）／ 他プロジェクト（make_article）は本基盤を**読むだけ** ／ **収集はログイン済み Cookie でのブラウザ閲覧のみ・X API 非使用・自動ログインは永久禁止**（2026-08-29 に旧 plan.md §法的・TOSリスク方針 と Non-Goal 8 から移送＝現行9工程に有効な現役ルール） | — |

## 2. システム全体像（X収集基盤）

```mermaid
flowchart LR
    Cookie[Cookie取得<br/>手動] --> BM[ブックマーク日次]
    Cookie --> TR[ライブトレーサー<br/>日3回]
    Cookie --> WK[週次バズ収集]
    Cookie --> KW[キーワード台帳週次]
    Cookie --> ART[X Articles検索・本文取得]
    Cookie --> ENG[エンゲージメント計測]
    BM --> OFF[make_article offense_shelf]
    TR --> OFF
    WK --> OFF
    ART --> OFF
```

## 3. データの入出力（I/O・repo をまたぐ線を重点）

| 機能 | input | output | 出所（ファイル:更新日） | source_env |
|---|---|---|---|---|
| ブックマーク→make_article | X ブックマーク画面 | `output/bookmarks.jsonl` → make_article `offense_shelf.py` が読む | 現行 scripts で照合（2026-08-14・出自ファイルは不在） | personal |
| トレーサー→vault | `configs/x_watchlist.json` | `output/x_tracer/` + vault `.raw/x-tracer-*.jsonl` | 同上 | personal |
| エンゲージメント計測（make_article 起動） | 投稿 URL 群 | likes/views/RT/reply/bookmark の JSONL | 同上 | personal |
| Cookie→autopost | ホスト Chrome | `x_profiles/`（autopost が symlink 参照） | `influx/CLAUDE.md:2026-08-02` | personal |

## 4. 各機能の役割（工程は名前で呼ぶ＝番号を振らない。2026-08-29 に P1〜P9 の番号を廃止＝外部からの参照が0件で、番号を保つために `P4'`/`P8''` のような派生記号が増えるだけだったため）

| 機能 | 役割（1行） | 実装 | 頻度 | 自動/人手 |
|---|---|---|---|---|
| Cookie取得 | ホスト Chrome から X の Cookie を抜く | `scripts/import_chrome_cookies.py` | 不定（期限14日推奨） | 🖐手動 |
| ブックマーク日次 | 本人ブックマークを取得し make_article へ渡す | `com.masa.bookmarks-daily`→`fetch_bookmarks.py` | 毎日07:25 | ⏰🐳 |
| ライブトレーサー | watchlist の投稿を監視・急上昇を通知 | `com.masa.xbuzz-tracer`→`x_watchlist_tracer.py` | 日3回 | ⏰🐳 |
| 週次バズ収集 | 検索スクレイプでバズcoーパスを作る | `com.masa.xbuzz-buzz-collect`→`x_search_collect_twittora.py` | 月曜20:30 | ⏰🐳 |
| 旧Grok経路（クエリ正本） | クエリ定義の置き場（実行は停止・7/1切替） | `scripts/grok_collect_twittora.py`（DEFAULT_QUERIES 正本） | 停止 | 🖐 |
| キーワード台帳 | ブックマーク差分から検索語台帳を更新 | `com.masa.x-keywords-weekly`→`obs-x-keywords` | 土曜10:00 | ⏰🐳 |
| X Articles形式検索 | 長文記事を `url:x.com/i/article` で拾う。**グローバル検索＋定点著者スコープ（`lane=offense` を6人ずつ `from:` OR・f=live）の2系統**（2026-08-29 追加＝グローバルの Top 1画面では定点著者の記事共有を取りこぼすため） | `scripts/search_x_articles.py` | 手動（launchd未配線） | 🖐🐳 |
| X Articles本文取得 | 記事 URL から本文を全文取得（fail-closed）。**保存上限は 100,000 字**（2026-08-29 に 12,000 から引き上げ＝長文が途中で切れたまま判定に回っていた）。**出力契約（P-MKA-35）= 成功は `status == "full"` かつ `text_truncated` が無い時だけ**——上限で切れた行は `status=full` のまま `text_truncated: true` が付くので、消費側はこの印を必ず検査する（切れた本文で合否を出さない） | `scripts/fetch_x_article.py` | 手動 | 🖐🐳 |
| エンゲージメント計測 | 自投稿の実数を取る | `scripts/fetch_engagement.py`（make_article ラッパー起動） | 投稿後24h/72h | 🐳 |
| 計測の唯一口 | X 投稿の数値（likes/replies/views/bookmarks/RT/quotes）を測る**唯一のオンデマンド計測モジュール**。取得経路（syndication / fxtwitter）を `sources` に残し、取れない値は 0 でなく `null` にする | `scripts/x_metrics_lib.py`（2026-08-19 新設・それまで経路ごとの独自実装で同じ投稿の数字が食い違っていた〔17/17件不一致・「万」パース全損で3万いいね→0保存〕） | 呼ばれた時 | 🐳 |
| 契約の見張り | 「0は書かない」契約の違反を検知する report-only の見張り。`output/bookmarks.jsonl` の**凍結行が増減していないか**と、新規行の指標が null かを検査（増えても減っても違反＝差し替え・null 化も拾う） | `scripts/check_metric_contract.py`（⚠️ docstring は「毎日実行」だが **launchd・runner への配線は 0 件**＝実行は手動・2026-08-29 実測。直近実行は `OK: 全267行・数値入り行 243（凍結値 243 と一致）・破損行 0`） | 手動（未配線） | 🖐 |
| ジャンル別 imp パイロット | 「儲かりそう・得だ」ジャンル別に X の投稿がどれだけ見られるかを測る（P-INF-21・2026-09-27 裁定）。検索で拾えた投稿（いいね下限なし）を母集団に、投稿ページの閲覧数÷プロフィールのフォロワー数をジャンル別に中央値・上位10%で出す。既存の値上がり検出 55 クエリとは別系統 | `scripts/imp_pilot.py`（collect→enrich→report）・`configs/imp_pilot.json`（ジャンル×クエリ・件数は jq で引く）・`data/imp_pilot/{posts,metrics,collect_log}.jsonl`・`output/imp_pilot_report.md`・追跡 `tasks/imp_pilot.md`。閲覧数は autopost 取得器の日本語 UI 欠陥を避けて自前で読む（`views_from_label`） | 手動（xstock-vnc・1 日 1 回まで） | 🖐 |
| 便の 1 行の記録・守りの札 | X の便（C＝@twittora_ の合鍵）ごとに〈予定・打てた・取れた・本当に 0 件・不明の 0 件・上限で切れた・失敗〉を 1 行残す／警告・ロック・本人確認・CAPTCHA の画面で札を書き、C の自動を全部止める（外すのは人） | `collector/x_run_record.py`→`data/x_runs/run_log.jsonl`・`collector/x_account_guard.py`→`data/x_guard/STOP.json`・再開 `scripts/x_guard.py --resume`（2026-11-29 P-ENV-335） | 各便の中 | ⏰🐳 |
| 用途ごとの 5 行 | AI日報の先頭に、用途（記事ネタ・客の声・相場・投資）ごとの便の結果・動かなかった便・週 1 のリサーチの止まり・相場の 1 日の跳び（兆しではなく候補）・札・合鍵の日数を出す | `scripts/x_youto_report.py`（予定の表 `configs/x_run_schedule.json`）←`~/.claude/scripts/ai_daily_report_run.sh` が呼ぶ（2026-11-29） | 毎朝 08:00 | ⏰ |
| リスト読み（信頼・投資） | X の非公開リスト 2 本を読み、前の回（投資は前の回・信頼は前の前の回）の頭まで届いたかを記録。投資は銘柄の印と理由の語がある投稿を兆しの候補に | `scripts/x_list_reader.py`・`configs/x_lists.json`→`output/x_lists/<名>/`（2026-11-29 P-ENV-335 案 2） | ⚠️ 未登録（2026-11-30 に番号を入れ、手で 1 回ずつ試した。plist は `config/launchd/com.influx.x-list-shinrai.plist`＝12:20・19:40／`com.influx.x-list-toushi.plist`＝06:50・包み `scripts/x_list_run.sh`〈打ち直しは 1 の時だけ〉。読み込みはオーナー） | 🖐🐳 |

> ⚠️ フォロワー計測（`fetch_followers.py`）は**定期実行に配線されていない**。呼び出しは `x_watchlist_tracer.py` の中だけ（2026-08-14 実測 grep）。

## 5. 道具の一覧（何を・どう使っているか）

| 道具（一般名） | うちでの使い方 | 使い方の癖・なぜ | 置き換えが起きうる部分 | source_env |
|---|---|---|---|---|
| X の Cookie セッション | 公式API不使用・全部 Cookie+スクレイプ。Cookie正本は influx 1箇所、autopost は symlink | 複製しない（正本一元化） | X API v2（有料）／拡張経由 | personal |
| Playwright の DOM スクレイプ | GraphQL 傍受でなく `[data-testid="tweet"]` を読む | **X の Service Worker が GraphQL の傍受を阻止する**（`page.on("response")` も `context.on("response")`＋`service_workers="block"` も 0 件・2026-03-27 実測）＝DOM 一択 | 公式API | personal |
| 無限スクロールの止め方 | `--max-scrolls` 固定でなく「増えない回数 N 連続＋最大実行時間」の複合条件・逐次 JSONL 保存＋checkpoint | 固定回数だと取り逃す／固定 sleep でなく DOM 要素数の増加を待つ | — | personal |
| launchd から Desktop 配下を叩く | plist は `/bin/bash -c 'exec …'` のラッパー方式で書く | **直接 python を起動すると macOS の TCC でブロックされ exit 2**（手動実行では Terminal の権限で通るため気づけない・2026-07-06 実害）。登録後は `launchctl kickstart` で即時テスト | — | personal |
| 長走行ジョブのログ | `> log 2>&1` の直接リダイレクト（`\| tail` を挟まない） | **パイプを挟むと exit code が tail の 0 でマスクされ、失敗が「完了」と通知される**（2026-07-07 に同日2回）。完了判定は通知でなく成果物の実在で行う | — | personal |
| X の検索演算子 | `min_faves:` `since:` `until:` `f=top` を組む | **3〜4語まで**（6語ANDは全滅→0件を「市場が空」と誤裁定した実害） | 公式API検索 | personal |
| Playwright（Python同期API） | headless Chromium で DOM からカード抽出 | 部品をスクリプト間で相互 import して再利用 | Playwright MCP／claude-in-chrome／Selenium | personal |
| ヘッドレス+Xvfb/noVNC | headless なのに `DISPLAY=:99` 必須・6080でVNC覗ける | 「headless なのに DISPLAY 必須」が定型（この1行が教訓の全文＝番号簿が無いため 2026-08-29 に ID `L001` を外した） | 完全ヘッドレス化 | personal |
| Docker（xstock-vnc 1コンテナ集約） | `docker exec -e DISPLAY=:99 xstock-vnc python3 …` の1行で叩く | Docker Desktop 自動起動+5分待ち／起動直後20秒スリープ。**この「待つ→無ければ起こす→暖機する」処理は runner 共通部品 `scripts/lib/xstock_vnc.sh`（`xstock_ensure_ready`）に集約**し、各 runner は source して呼ぶだけ（2026-08-29 に `price_universe_run.sh` / `sedori_trend_run.sh` / `xprice_watch_run.sh` を統合＝手書きが3箇所に散って tracer だけ復旧処理が無く止まった実害から。**新しく手書きしない**） | 収集単位でコンテナ分割 | personal |
| launchd | X収集の定時**4本**（ブックマーク日次・トレーサー日3回・週次バズ・キーワード週次。定義は `~/.claude/launchd/`）＋語収集 `com.influx.sedori-trend` 1本＋発見器 `com.influx.price-discover`（日曜・水曜10:40〔2026-10-04 週 2 便化 P-INF-29〕・X検索→新商品名の候補キュー・2026-08-30 再稼働・2026-10-03 候補ごとに初出時刻 `first_posted_at`／`first_seen` を保存〔初出レーン P-INF-25・採点は事象 30 件で〕・2026-10-04 その事象の裏取り台帳は手動 `scripts/x_factcheck_draft.py`〔P-INF-26〕。定義は influx `config/launchd/`・機能の正本は `influx-stock-algo-architecture.md` 商品価格レーン直下）。**2026-08-13 に3本停止**（`x-update-proposals` / `xbuzz-weekly-pick` / `xbuzz-weekly-review` → `~/.claude/launchd/_disabled/`）。plist は薄く、リトライ・通知は runner 側 | ログは `~/.claude/state/<job>.{out,err}.log` に集約 | cron／GitHub Actions | personal |
| macOS 通知（osascript） | 収集失敗・急上昇を通知 | **通知方針の正本はここ1枚**（2026-08-29 集約・株アルゴ側 §5 はここを指す）。原則3つ= ①**成功でなく失敗を通知**（8日間気づかれなかった実害から）②「沈黙＝順調」に見えないよう**成功語だけを watch せず全終端（成功・失敗・ハング）を拾う** ③実装は runner 共通部品 `scripts/lib/xstock_vnc.sh` の `xstock_notify`（AppleScript を壊す文字を落としてから渡す・各所の独自実装はここへ寄せる） | Slack/Discord webhook | personal |
| JSONL 台帳 | append-only・URL重複スキップ | 過去行を書き換えず取り消しも新行 | DB化（不変性保証が条件） | personal |


### 5.2 環境変数（4件・2026-08-29 に `.claude/docs/architecture.md` から移送＝退役前の受け皿）

| 変数 | 必須 | 用途（読み手） |
|---|---|---|
| `ANTHROPIC_API_KEY` | LLM 呼び出し時 | Claude API キー（`collector/llm_classifier.py:63`） |
| `XAI_API_KEY` | research 時 | xAI Grok API キー（`scripts/run_research.sh:18`・`.envrc` 経由） |
| `DISPLAY` | Docker 実行時 | X11 ディスプレイ。**VNC コンテナは `:99` 固定**（headless でも必須） |
| `TZ` | 自動設定 | `Asia/Tokyo` |

### 5.1 AI 資産（スキル・コマンド・hook）

> 本節は全行 `source_env: personal`（環境側の持ち物・会社データを含まない）。

> 用途は §5 と同じ**突合表**（外部の活用術を自分の運用に当てる）。X で流れる「Claude Code 活用術」はこの層に当たるため、
> ここが空白だと投稿を「うちの何が良くなるか」に翻訳できない。
> **載せるのはこのプロジェクト固有のものだけ**。全プロジェクト共通のグローバル資産（skill 83本・コマンド 26本・hook 74本・2026-08-14 実測）は環境側の持ち物なので数だけ書き、個別列挙はしない。

| 資産 | 種別 | うちでの使い方（1行） | 使い方の癖・なぜそうしているか | 置き換えが起きうる部分 |
|---|---|---|---|---|
| `refresh-x-cookies`（`.claude/skills/`） | skill(自前・repo 内) | macOS Chrome のプロファイルから X の Cookie を抜いて暗号化保存 | **VNC Playwright 経路は bot 検知強化で廃止（2026-04-21）**。Chrome に X ログイン済みなら1コマンド | 公式 API（費用の裁定で不採用） |
| `x-post-to-kpi`（`.claude/skills/`） | skill(自前・repo 内) | X の投稿URLを KPI 仮説として取り込むかを判定する手順 | **投稿を読み切ってから判定**（本文・長文フィールド・添付図・スレッド続き）。既存カタログと重複照合し、実装可否まで見てから事前登録へ | — |
| `stop-influx-loop-closing.sh` | hook(global・**influx 専用**) | セッション終了時に周回の締めを機械催促する | プロジェクト名が焼き込まれた唯一の hook＝他プロジェクトには効かない | 各プロジェクト版の横展開 |
| `research-isolation` / `git-safety-reference` | skill(global) | 探索を main から隔離する型／git 事故の防止 | 思想は global・influx 固有の要点は repo CLAUDE.md 側 | — |

**この表の読み方**: X 収集側の固有資産は **2 本＋専用 hook 1 本**。収集の入口（Cookie）と出口（KPI 化）は固めたが、**間の「集めたものを判定する」層に固有資産が無い**。

## 6. 既存正本へのリンク（吸収しない）

| 情報 | 正本（ファイル） | 所有 |
|---|---|---|
| 目的・成功基準 | `plan.md`（⚠️ 4-5月停止・株アルゴ寄り＝§8参照） | リンク先 |
| 収集クエリの中身 | `scripts/grok_collect_twittora.py` DEFAULT_QUERIES | リンク先 |
| 群をまたぐ配線・障害史 | vault `02_Ai/x-buzz/notes/x-buzz-architecture.md` | リンク先 |
| **株アルゴ系統（同 repo のもう1系統）** | `influx-stock-algo-architecture.md`（repo 直下・2026-08-09 新設） | リンク先 |
| **詳細リファレンス**（分類カテゴリ・テンプレ対応表・データスキーマ） | `.claude/docs/architecture.md`（⚠️ **2026-08-29 退役進行中**: §モジュール構成・§データフローは 5/2 停止／§環境変数は本書 §5.2 へ移送済み／§インフルエンサーグループ定義（文書6群 vs 実体8群）・§collect_tweets オプション（`--scrolls` 文書10 vs 実装20）・「Few-shot 46例」（実 51）は**実装と不一致＝読まない**。カテゴリ定義の正本は `collector/config.py`） | リンク先 |

## 7. 未反映キュー（機械が積む・人が消す）
- [ ] 2026-09-21 `inventory_discover_iip.py` を更新（この文書への反映を確認）
- [ ] 2026-09-22 `flea_panel_run.sh`、`flea_panel_track.py`、`flea_panel.json` を更新（この文書への反映を確認）
- [ ] 2026-09-24 `trend_stock_screen.py` を更新（この文書への反映を確認）
- [ ] 2026-10-03 `build_shikomi_list.py` を更新（この文書への反映を確認）
- [ ] 2026-10-03 `x_vocab_backfill_eval.py` を更新（この文書への反映を確認）
- [ ] 2026-10-03 `_tmp_x_leadlag_now.py` を更新（この文書への反映を確認）
- [x] 2026-09-27 `imp_pilot.py`、`imp_pilot.json` を更新 → §4「ジャンル別 imp パイロット」に反映（同日）
（空。2026-09-14 の点検で2件を消化＝**どちらも本書の対象外**: `fxnia_forward_eval.py`・`fxnia_forward_launchd.sh`（2026-09-02 のゼロ除算修正と不要な `ANTHROPIC_API_KEY` チェック撤去）は**株アルゴ側のインフルエンサー前向きレーン**（→ `influx-stock-algo-architecture.md` §4-3）／`_tmp_dram_chain_returns.py` は `_tmp_*` の使い捨て（§1 Skip 対象）。
2026-08-29 には 5件を1件ずつ判定して消化＝内訳: **株アルゴ側の対象で本書には載らない** 8本
〔`gen_center_pin_types` `x_mention_dict` `x_mention_extract` `xprice_watch_run` `build_trial_fingerprints`
`tdnet_event_profile` `coverage_census` `price_universe_check`〕／**本書に既出で追記不要** 3本
〔`fetch_bookmarks`= §4「ブックマーク日次」・`bookmarks_keyword_common`= §4「キーワード台帳」・`x_metrics_lib`= §4「計測の唯一口」〕／
**⚠️ 訂正（同日中）**: `check_metric_contract` を株アルゴ側と判定したのは誤りで、実体は
`output/bookmarks.jsonl` を見る **X収集側の見張り**（本書 §4「契約の見張り」へ反映済み）。
※ 見張りは `scripts/` 全体を見るため株アルゴ側の変更もここへ積まれる。積まれたら「本書の対象か」を先に見る。）

<!-- stop-paired-docs-guard が scripts/configs/docker を触ったのに本書未更新の時に1行積む。人が更新したら消す。 -->

## 8. 矛盾・未確定（結論は書かない・移送先だけ）

- ✅**決着（2026-08-29・断捨離監査 第2周 I-19/I-22）**: 旧 `plan.md` は「## 目的」節を新設して現状へ更新（以下 M0〜M6 は旧構成前提と明記）。`.claude/docs/architecture.md` は**節ごとに読める/読めないを仕分けて退役進行中**（環境変数は本書 §5.2 へ移送済み・カテゴリ定義の正本は `collector/config.py`）。旧2段階分類パイプラインは退役済み
- **未確定**: 「X収集基盤14本」の件数（vault 記述）とスクリプト実体の1対1照合は未実施（**件数の焼き付け自体が腐る型**＝照合するなら本数は書かず引き方を書く）
- **未確認**: 週次ピック runner は 7/26 以降不発 →2026-08-08 にループ型で復旧（別途）。※ フォロワー計測の配線は 2026-08-14 に実測して §4 に反映済み
