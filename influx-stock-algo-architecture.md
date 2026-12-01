---
project: influx（株アルゴ研究系統）
type: architecture
artifact_role: repo-canonical
owners: MASA
last_verified: 2026-09-14
点検 2026-09-14: 実体 203 本・変更 27 本・直した行 7
sensitivity: personal
pair:
  - scripts
  - config
  - docs
architecture_version: 1
---

# influx / 株アルゴ研究 architecture（機能マップ）

> 株アルゴ研究系統が「いま実在する機能・道具・データの流れ」を1枚で説明する repo 正本。
> ⚠️ **influx は2系統が同居**する: **①株アルゴ研究（本書の対象）** と **②X収集基盤**。
> ②は兄弟ファイル [`influx-architecture.md`](./influx-architecture.md) が持つ（2026-08-08 オーナー裁定で2系統分割）。
> 数値定義・閾値・合格基準→ `docs/stock-algo-kpi-catalog.md`／事前登録と試行の記録→ `docs/` `data/kpi_trials/`／現在地→ `tasks/`。
> ここは**境界・I/O・道具・索引のみ**。個別銘柄・保有・損益は一切書かない（工程と道具だけ）。

## 1. 責務と非責務（最初に固定）

- **持つ**: 株アルゴ研究の機能境界・工程間の I/O・使っている道具の一覧・既存正本への索引
- **持たない**（リンクで指す）: X収集基盤の一切（→ 兄弟ファイル）／目的・成功基準（→ `tasks/stock_algo_kpi_loop.md`）／合格基準・α体系・ベースレート・pending 規約（→ `docs/stock-algo-kpi-catalog.md`）／個別仮説の事前登録本文（→ `tasks/*_preregister.md`）／試行の実データ（→ `data/kpi_trials/trials.jsonl`）／現在の裁定待ち（→ `tasks/segment_expansion_review.md`）

### AI の Read / Write / Skip（vault-map）

| 区分 | 対象（パス・パターン） | 備考（なぜ） |
|---|---|---|
| **Read** | 本ファイル / `docs/stock-algo-kpi-catalog.md` / `tasks/*.md` / `config/paper_watchlist.json` / `config/launchd/` | 株アルゴの実態の正本はここ（CLAUDE.md・plan.md ではない・§8） |
| **Write** | `scripts/`（検定・スクリーンの改修）/ `tasks/*.md` / 本ファイル§7 未反映キュー / `config/` | 実装と追跡 |
| **Skip** | X収集系の scripts・tasks（別系統→兄弟ファイル）/ `scripts/_tmp_*.py`（使い捨て・27本）/ `output/_tmp_*` `output/_scratch_*` `output/_probe*`（探索の残骸）/ `data/jquants/` `data/edinet/` `data/tdnet/`（巨大な生データ）/ `tasks/lessons.md`（パーミッション600） | 別事業・一時物・巨大・保護 |
| **Rules** | ① `data/kpi_trials/*.jsonl` は **append-only**（過去行を書き換えない・取り消しも新行）② 事前登録は SHA-256 凍結後**変更＝仮説の放棄**（AIが勝手に条件を直さない）③ Bonferroni 分母＝ trials.jsonl 行数、**分母の圧縮は恒久禁止** ④ 新規仮説の凍結前に必ず Codex 敵対レビューの GO を取る ⑤ ホスト上 `pip install` 禁止（Docker `xstock` 経由） | — |

## 2. システム全体像（二層構造）

```mermaid
flowchart LR
    subgraph EV[証拠ループ 検定]
      P1[仮説の在庫化] --> P2[事前登録<br/>SHA-256凍結]
      P2 --> P3[敵対レビュー<br/>GO/NO-GO]
      P3 --> P4[in-sample検定]
      P4 --> P5[判定 verdict]
      P5 --> P9[試行整理<br/>pending解消]
      P5 --> P10[多重比較の感度]
    end
    DS[データ源<br/>J-Quants/EDINET/TDnet/日証金] --> P4
    P5 --> P6[前向き配線<br/>watchlist]
    subgraph DL[配信ループ 表示]
      P6 --> P7[毎朝スクリーン] --> P8[表示層ビルド] --> P14[vaultミラー]
    end
    P7 --> LG[(台帳 append-only<br/>trials/ledger/run_log)]
    LG --> P10
```

## 3. データの入出力（I/O・系統をまたぐ線を重点）

| 機能 | input | output | 出所（ファイル:確認日） | source_env |
|---|---|---|---|---|
| データ取得 | J-Quants / EDINET / TDnet / 日証金 / e-Stat / 商品価格 | `data/jquants/` `data/edinet/` `data/tdnet/` `data/jsf/` ほか | `scripts/jq_fetch.py` ほか実在確認:2026-08-09 | personal |
| 検定→台帳 | 上記 bars・fins | `data/kpi_trials/trials.jsonl`（114行） | 実測 `wc -l`:2026-08-09 | personal |
| 毎朝スクリーン | `config/paper_watchlist.json`（19件）・当日 bars | `output/paper_today.md` / `data/paper_trades/ledger.jsonl`（576行） | 実測:2026-08-09 | personal |
| 表示層ビルド | ledger・meta・watchlist の凍結値 | `output/recipe_shelf.md` / `output/daily_reco.md` | 実測（mtime 2026-08-07）:2026-08-09 | personal |
| pending 解消 | trials の pending 行 | `data/kpi_trials/resolutions.jsonl`（82行・**trials には書かない**） | `tasks/pending_verdict_flow.md`:2026-08-08 | personal |
| 実行証跡→vault | 日次実行 | `data/monitoring/run_log.jsonl` + `run_log_hashchain.txt` → vault へ別媒体ミラー | 実在確認:2026-08-09 | personal |
| **X収集基盤から借りるもの** | 兄弟系統の Cookie セッション・Playwright 部品 | `price_watch` / 銘柄言及抽出 / インフルエンサー capture が利用 | [`influx-architecture.md`](./influx-architecture.md) | personal |

## 4. 各機能の役割（工程は名前で呼ぶ＝番号を振らない。2026-08-29 に P1〜P15 の番号を廃止＝外部からの参照が0件で、番号を保つために `P13'`/`P13a`/`P13b` のような派生記号が増えるだけだったため。図のノードIDは mermaid の内部識別子で本文からは呼ばない）

| 工程 | 役割（1行） | 実装（実在確認済み） | 頻度 | 自動/人手 |
|---|---|---|---|---|
| 仮説の在庫化 | 外部リサーチ・X採掘・棚卸しでバックログを作る | catalog §8 | 不定期（**現在停止**） | 🖐＋AI |
| 事前登録 | 1本を §7-X 節に書き SHA-256 で凍結してから測る | catalog §7 / `tasks/*_preregister.md` | 1周ごと | 🖐 |
| 既試行の重複照合（dedupゲート） | 新しい候補が「既に試した／棄却した／回避確定」と近傍でないかを機械照合する署名表を作る。台帳 `trials.jsonl` と catalog §7-D/§8-2/§7-AF を read-only で読み、`data/kpi_trials/trial_fingerprints.json` を生成 | `scripts/build_trial_fingerprints.py`（2026-07-18 承認） | 収穫・事前登録の前 | 🐳 |
| 敵対レビュー | 凍結前に GO/NO-GO を取る（NO-GO は素直に受ける） | `/adversarial-review` + Codex MCP | 事前登録の直後・必須 | 🖐 |
| in-sample 検定 | 統計量を計算し台帳に1行 append | `scripts/kpi_event_study.py` | GO後1回 | 🐳 |
| 判定 (verdict) | 5基準で pass候補 / fail / pending を出す | 同 `judge()` | in-sample 検定と同時 | 🐳 |
| 前向き正式合格の判定（合格基準 v2・2026-10-04） | 正式合格 = v1（§7 各節の凍結条件）∩ 絶対EVの頑健条件 ∩ **対TOPIX超過EV**の頑健条件（2か月クラスタ頑健 t・系統別 α_eff）。ラベル formal_pass / formal_fail_excess / formal_fail / formal_pending_topix / window_expired。**本数の数え方の正本は `count_formal_passes`**（棚・朝便はこれだけを使う）。別レーン（tob・pair・fxnia/okasira）にも AND で同時適用・short_forward は対象外。`--dry-run` は件数のみ（成績を出さない）。**正式判定ランナー（成熟・完全性監査・trials 追記）は未実装＝別タスク** | `scripts/formal_excess_v2.py`／tests `tests/test_formal_excess_v2.py`／規則の正本= catalog §6付記V・`tasks/topix_excess_criterion_v2.md`（凍結） | 各系統の成熟後に1回（2027-08〜） | 🐳 |
| 前向き配線 | 運用開始ライン充足の系統を watchlist へ | `config/paper_watchlist.json`（19件） | 裁定後 | 🖐＋自動 |
| 毎朝スクリーン | 当日シグナルを出し台帳へ記録（2026-10-04 テーマ初動 v0 `theme_cluster_v0` を観察枠に追加＝`scripts/kpi_theme_cluster_signals.py`・受益クラスタの初動日に受益銘柄全部を記録だけ・FROZEN_START 2026-10-05・`daily_reco.md` 観察のみ表に `x_shortage_map.x_backing` の X 裏取り列・tasks/theme_cluster_v0.md。**開示表題の供給側レーン `tdnet_supply_lane.py`**〔2026-10-04 P-INF-29・表示ビルドの前段で `--days 3`・台帳 `data/tdnet/supply_lane.jsonl`・`daily_reco.md` 🏭 節・記録だけ・採点の事前登録= docs §16o-3 追記10〕。index の読み方は `tdnet_index_lib.py` に 1 箇所化〔発見器② `driver_discover_boj.py` と共有〕） | `scripts/daily_screen.py` | 平日07:30 | ⏰ |
| 表示層ビルド | 棚と当日推奨を md に組む（正式合格の本数は `formal_excess_v2.count_formal_passes`・実戦投入可は別欄＝朝便は棚の見出しを写す） | `scripts/build_recipe_shelf.py` / `build_daily_reco.py` | 平日07:30 | ⏰ |
| 試行整理 | pending を5値の語彙で終端へ（判決ではない） | `scripts/kpi_pending_resolutions.py` | 日次audit／裁定は四半期 | ⏰＋🖐 |
| 多重比較の感度確認 | 分母＝台帳行数で調整後CIを見る | `scripts/kpi_bonferroni_check.py` | 周次 | 🐳 |
| 一括スクリーニング | 宣言グリッドを FDR で流す | `scripts/kpi_screen_batch.py` | **現在禁止**（catalog §6拡張5項） | 🐳 |
| EV estimand v2 | 月等ウェイト two-stage で EV を出す | `scripts/ev_estimand_v2.py` / `kpi_event_study.ev_v2_summary` | 改定時 | 🐳 |
| 商品価格レーン | 外部価格の発火→受益カード→前向き記録（発火・通知・evaluation 行に受益タイプを付与 2026-08-15）。**仕込み型の閲覧面は `output/daily_reco.md` の「🌱 仕込み型」節に一本化**（2026-08-16・毎朝 daily_screen 経由で対TOPIX超過を再計算。`build_shikomi_list.build_rows()` が計算の Canonical・同モジュールは永続ファイルを書かない＝第二の閲覧面を作らない。週次ジョブは forward_log の更新のみ担当） | `scripts/price_universe_check.py`（`--only <系列ID>` で新系列1本だけ投入可・2026-08-19）/ `monthly_sources.fetch_boj_bulk`（日銀の一括ファイルから品目別を取る `type: boj_bulk`・§16y） / `monthly_sources.fetch_iata`・`fetch_jsea`（IATA 旅客RPK 前年比・日本船舶輸出組合の輸出船契約CGT＝IHI型スクリーニング候補のセンターピン系列 `type: iata`/`jsea`・§16z・2026-09-13）/ `monthly_sources.fetch_iip_inventory_ratio`（鉱工業指数 業種別 在庫率・季節調整済 7 本＝**低下で鳴る** `alert.yoy_pct_down`・e-Stat 経由・工作機械受注の内需/外需 `part` 2 本と併せ環境指標・受益カードなし・§16o-3 追記11・2026-10-04）/ `price_universe_check.parse_dramexchange`（DRAM DDR5 16Gb スポット `dram_spot_ddr5_16gb` を 2026-09-13 登録＝P-INF-16 裁定a・**受益カードは結線しない**〔装置は数量型・DRAM 本体の価格受益は海外§16w の別 task〕） / `build_shikomi_list.py` / `xprice_watch_run.sh` / `x_shortage_map.py`（X品薄レーンの受益銘柄マップのローダ＝B2B価格レーンと同じ帰属規律を X 側にも通す共有部品。**`confirmed` の定義は「E1/E2 の証拠が1つ以上 **かつ** center_pin の `pin` が当該生産連鎖と同定義」で `docs/price-watch-universe.md` §0b と同文に一本化**〔2026-08-31 P-INF-12 Q2〕・`subject_op_pct` は非開示なら 0 でなく null・分母は連結〔同 Q1〕） | 月曜11:00＋毎日22:10 | ⏰ |
| 予兆レーン（2026-10-03 オーナー裁定 a・§16o-3 追記7） | 本発火（週 +5%／4週 +10%）より低い閾値 `early`（週 +3%／4週 +6%）で立つ早期通知。**別レーン**＝通知見出し「🔔 予兆」・前向き台帳 `lane=early`（本発火の n≥100 検定の分母に混ぜない・重複排除もレーン内のみ）。遡り採点では発火は 2 ヶ月早まるが勝率は基準並み＝半年後（2027-04）に本発火と並べて存廃を決める | `configs/price_universe_sources.json` `early` / `scripts/price_universe_check.py` / `scripts/price_watch_forward.py`（`lane`） / `scripts/price_universe_run.sh` | 月〜金 11:00（本線と同じ） | ⏰ |
| 月次レーンのエピソード規則（2026-08-30 P-INF-11・事前登録 spec_version 3） | 月次系列は**閾値を新たに跨いだ公表月だけ発火**（毎月同じ発火を数え上げない）＋前向き台帳は同じ (系列, 銘柄) を**6ヶ月以内は再記録しない**＝1つの値上がり局面を1エピソードとして数える。トリガー4種は事前登録側に明記 | `scripts/price_universe_check.py` / `scripts/price_watch_forward.py` | 月曜11:00 | ⏰ |
| 発見器（新商品名の候補キュー） | 低閾値の汎用16クエリ（値上げ/値上がり/品薄＋2026-10-03 P-INF-22 追加の品不足/入手困難/供給不足/逼迫・調達難は同日便 3 で除外・**2026-10-04 P-INF-29 案 2 で 払底/納期長期化/割当/受注残/生産振替/争奪＋供給側の 増産/生産能力増強/フル稼働 の 9 語追加・便は日曜＋水曜の週 2 回〔案 3〕**・min_faves:20・**1 回の実行で過去 7 UTC 日を 1 日ずつ回す**〔`--days 7`・記録済みの日は自動スキップ・2026-10-03 P-INF-22 Q2=a。旧= 前日 1 日分のみ＝7 日中 6 日が未観測〕・凍結の回帰= `tests/test_price_watch_discover_vocab.py`・窓の回帰= `tests/test_price_watch_discover_window.py`・**初出レーン 2026-10-03 P-INF-25= 候補ごとに `first_posted_at`／`first_seen` を保存・subject の `discover_tokens` で受益銘柄を人が付ける・採点は事象 30 件で 1 回〔事前登録= `docs/price-watch-universe.md` §16o-3 追記9c・回帰= `tests/test_price_watch_discover_first_seen.py`〕**・**裏取りレーン 2026-10-04 P-INF-26= 事象ごとに取り直し・同一記事の束ね・元報道の公開時刻・遅れラベルを `scripts/x_factcheck_draft.py draft` が台帳 `data/x_price_watch/factcheck_ledger.jsonl` へ下書きし、人が `fill` で〈一次到達／出所ラベル／範囲〉を埋める〔手動・週 1 回・詳細= 同 §16o-3 追記9d・回帰= `tests/test_x_factcheck_draft.py`〕**）を X から集め、ユニバース台帳に無い商品名候補をルール抽出→採点→`data/x_price_watch/discovery_queue.jsonl` へ append（上限20/回・**候補は通知の対象ではなく週次レビュー用**・売買判断には5チェック必須＝`docs/price-watch-universe.md` §発見器運用）。2026-08-01 以来手動のみだったものを **2026-08-30 に launchd `com.influx.price-discover` で再稼働**（オーナー裁定・`tasks/shortage_goods_expansion.md` B-1〜B-3）。runner は候補ありなら件数を Mac 通知・ログイン壁/失敗は失敗通知。LLM精製段はコンテナ内 `ANTHROPIC_API_KEY` が実キーの時のみ（2026-08-30 実走ではプレースホルダで**スキップ＝ルール候補のみ**） | `scripts/price_watch_discover.py`（xstock-vnc 内・maaaki Cookie）/ `scripts/price_discover_run.sh` / `config/launchd/com.influx.price-discover.plist` | 日曜・水曜10:40 | ⏰ |
| 発見器②（一次統計の未監視ドライバー） | 日銀 CGPI/SPPI の一括 zip **全品目**（重複指数族を除外）を読み、`price_universe_sources.json` で未監視の品目を前年同月比の大きい順に列挙＋TDnet 直近90日の供給側語（価格改定/値上げ/増産/受注停止/出荷停止/供給/生産能力/設備投資）を TOP1000 と照合＋上位品目に center_pin の pin/note/name をキーワード照合（3文字以上・系統語 map・**sign 列= ＋受益候補／−損失候補／?**・コスト側 note が優先）。**候補であって tier ではない**（帰属は `beneficiary-attribution`）。手動実行・定期化なし（2026-08-30 新設・P-INF-10 裁定 a の主入口。初回で外航タンカー/フィッシュミール/コバルト/すず/荒茶の5系列を新設） | `scripts/driver_discover_boj.py` → `output/driver_discover.md` | 手動 | 🖐 |
| 発見器③（一次統計の数量側＝在庫・在庫率） | 経産省 鉱工業指数（IIP・2020年基準）の業種・財別 原指数 月次（`b2020_zom1j.xlsx`・**取得元は 2026-10-04 から e-Stat「財別／月次／原指数」**〈経産省サイトは WAF で機械取得不可・同一ブックを実測照合〉・在庫／在庫率／出荷／生産の4シート・約64項目）を取り、在庫率の前年同月比で〈在庫率↑＋出荷↓＝供給過剰候補（値下がりの裏付け）／在庫率↓＋出荷↑＝品薄候補（値上がりの裏付け）〉を上位 15 ずつ列挙し、center_pin へ語の部分一致で候補会社を付ける（発見器②の `match_companies` を再利用・帰属 tier は付けない）。値段側（発見器②）だけでは「需要増か供給減か」を識別できない（敵対レビュー 2026-09-21 一致）ため数量側を足した。fail-closed= 最新月が4ヶ月超 stale／項目 50 未満／必須シート欠け→exit 2。**手動実行・定期化なし**（2026-09-21 新設・オーナー裁定「在庫の統計を入口に足す」・`tasks/inventory_stat_entry.md`）。品目別ワークブックは未特定（`b2020_ygzosm1je` は生産予測指数で別物） | `scripts/inventory_discover_iip.py`（`--offline data/iip/b2020_zom1j.xlsx`・`--selftest`）→ `output/inventory_discover.md`・保存先 `data/iip/` | 手動 | 🐳/🖥 |
| フリマ固定パネル（指数の無い消費財の需給・P-INF-19 2026-09-22） | Yahoo!フリマ 1 板で `configs/flea_panel.json` のクエリ（`jq '.queries|length'` で引く）ごとに出品中（既定URL）と売却済（`?sold=1`）の先頭100件を日次で取り、**出品ID単位**に〈初見日・最終出品中観測日・売却観測日・価格〉を `data/flea_panel/state.json` に持つ。日次要約 `data/flea_panel/daily.jsonl`= open_n／new_open／stale_n（7日以上前初見でまだ出品中＝売れ残り）／sold_new（今日初めて売却済で観測＝成約）／open_median／sold_median（＝値上がり）。生の観測は `snapshots/<date>.jsonl`（git 非追跡）。fail-closed: 埋め込み JSON 無し・両面 0 件は error・exit 2（pokeca 取得器が `?sold=1` 無しで売却済 0 件を「該当なし」扱いした穴の対策・敵対レビュー wf_89f4bfe8-904 一致）。**銘柄は付けない**（対象の消費財 5 群は受益 0＝7/28 分類）。**2026-10-04 P-INF-29 案5: クエリに任意の `subject`（X 品薄対応表 `configs/x_shortage_map.json` の受益 subject id）を持たせ daily 行に出す＝受益銘柄は subject 経由で引けるが判断・発火には使わない（記録だけ）。紐付けは secondary-resale（resale 品目 7 本）のみ＝kaden-neage（定価改定）・aircon-reizouko（量販の新品販売）はフリマ中古が代理にならず、used-car は既存「中古車 車体」の観測がラジコン・膜厚計で車体を測れていない（`tasks/flea_panel_subject_link.md`）**。指数のある商品は本パネルでなく price_universe（オーナー原則 2026-09-22） | `scripts/flea_panel_track.py`／`scripts/flea_panel_run.sh`／launchd `com.influx.flea-panel`（21:40・2026-09-23 登録済み）／tests `tests/test_flea_panel_track.py` 19 件 |
| 海外上場の受益カード（§16w・2026-08-17 P-08c裁定） | 商品の供給ショックは受益者が海外に偏るため、受益カードに海外銘柄を認める。`market`/`ticker`/`benchmark` 必須・**対TOPIX前向き台帳には入れない**（`skipped_foreign` に理由を残す）・通知は `[IE]Glanbia plc` 形式。初カード= Glanbia plc（dry-whey 系列）。**2026-08-18 時点で15枚**（確証7/仮6/却下2）。同一系列に複数カードが載る（例: ウラン= KAP+CCO）ため、記録は**銘柄単位に畳む**——同一 ticker が系列をまたいで属性違い（benchmark/tier）で登録されていたら警告を出す（2026-08-18 追加） | `foreign_forward.py`（記録＋backfill＋評価）/ `price_universe_check.beneficiaries_display` / `price_watch_forward.record_firings`（除外側） | 本線と同じ（月曜11:00・独立ジョブではない） | ⏰ |
| 監視カバレッジの物差し | 「独立ドライバー×稼働取得経路×関門通過カード」の重複除外集合を数える（P-08a 裁定 2026-08-17・入力件数では面積を測らない）。§16v の浸透カード有無で食品ミュートの部分解除も反映。出力= `output/coverage_census.md`。**`--selftest` に実 config の不変条件「確証カードを持つ系列が上昇ミュートで死んでいない」を内蔵**（2026-08-18 P-08e の再発防止・config 不在は FAIL 扱い） | `scripts/coverage_census.py`（判定の正本は `price_universe_check.pass_through_cards`） | 手動（**カード追加のたびに実行**＝鳴らす経路の有無を確認） | 🖐 |
| トレンド株リスト（2026-09-24） | 時価総額・高値からの下落率・50日線で絞った会社を、**東証33業種ではなく center_pin の pin・sign** でトレンド（AI／AIの設備投資／資源／国の予算／金利）に振り分け、200日線に近い順に並べる。台帳の pin が狭い会社は決算の事業別利益で裏取りした例外（overrides）、台帳にない会社は未確認の候補（candidates_not_in_ledger）として別節に出す。直近120営業日に**アクティビストの新規5%報告**が出た会社に印（判定は `kpi_activist_signals.generate_activist_signals` を再利用・EDINET キャッシュは `edinet_fetch.py` で補う・2026-09-24 追加）。件数は N／N 社で出力 | `scripts/trend_stock_screen.py` ＋ `config/trend_map.json` → `output/trend_list_<日付>.md`／tests `tests/test_trend_stock_screen.py` 7 件 | 手動 | 🖥 |
| 受益タイプ一覧 | center_pin 977社を型別一覧 md に組む（ラベル正本= `x_mention_dict.PIN_TYPE_LABELS` を共有） | `scripts/gen_center_pin_types.py` → `output/center_pin_types.md` | 手動 | 🖐 |
| 有報 KPI 台帳（2026-10-08・50 社の試走まで） | 有価証券報告書（EDINET type5 CSV・直近 3 期）から 7 節＋連結/セグメントの金額要素を抜き、決算説明会 PDF を足して Claude（Sonnet 5）に「何が売れると利益が増えるか」を品目＋KPI の形で 1 期 1〜3 行書かせ、需要 3 条件（区分の利益構成比 ≥30%・区分売上 +5% かつ利益増・連結粗利率が前期比で下がらない）を機械判定して `products.json`／`summary.md` に出す。50 社試走は完了（`yuho_judge.py --all` → `output/yuho/trial_summary.md`・埋まり率 48/50・記録= vault §13b）。**台帳 `data/center_pin/` への列追加・遡り検証・962 社展開は未着手**（P-INF-36 裁定待ち）。実 API は未実行（鍵は入れない裁定・Claude Code の Sonnet サブエージェントが 1 docID 1 体で代走）。正本= `src/features/disclosure_kpi/plan.md`・`tasks/disclosure_kpi_ledger.md`・vault `influx-disclosure-kpi-ledger-2026-10-07` | `scripts/yuho_fetch.py` → `data/edinet/yuho/<code>/`（gitignore）／`scripts/ir_pdf_text.py`／`scripts/yuho_read.py`／`scripts/yuho_judge.py` → `output/yuho/<code>/`／tests `tests/test_yuho_*.py`（件数は `unittest` の出力で引く） | 手動 | 🐳 |
| ニュース供給ショック | 商品名つき供給ショック（禁輸・スト・攻撃）を Google News RSS から検知→受益カード銘柄を型付き通知＋前向き記録（入場条件=§16u・プレレジ凍結 2026-08-16）。**2026-10-12 から新しい版 v3 を並走**＝ v2 の通知対象のうち掲載から便まで 2 日以内の事象に印 `v3_target` を付けるだけ（v2 の発火条件・config は不変・事前登録 `tasks/news_shock_preregister.md` §8・P-INF-47 b） | `scripts/news_shock_collect.py` / `news_shock_eval.py` / `news_shock_run.sh` → `data/news_shock/news_log.jsonl` | 毎日07:20+19:00（launchd **稼働中**（2026-08-16 登録・`launchctl list` に `com.influx.news-shock` と `news-shock-probe` の2本・2026-08-29 実測） | ⏰（Docker不要） |
| 品薄予兆の前向き測定（P-INF-43 b・2026-10-10） | ① 店頭・フリマ・EC の品薄・値上がりの**手前で鳴る源**を 60 日見張り、発火後 60 日以内に ① が起きた割合（空振り率）を測る。源= Wikipedia 閲覧数の週次見張り（週合計 ≥2.0×直前 8 週中央値・下限 200/週・題名 50）＋ 公式告知・業界予測の RSS（Google News ja 42 主題＋発行元 feed 6 本・語彙族 official_notice／industry_forecast・除外/否定/方向語）。① は計器の値から〈成立/不成立/不明〉を作る（flea_panel 相対 1.2 倍／price_universe 週次 1.2 倍・月次 yoy +20%）。**事前登録= `tasks/shortage_presign_forward.md` §事前登録（結果を見てから変えない）**・P-INF-42 遡り測定（`data/shortage_presign/events.json`）で合格した源の昇格 | `scripts/wiki_pv_watch.py` / `wiki_pv_watch_run.sh`（`configs/wiki_pv_watch.json`）→ `data/wiki_pv_watch/ledger.jsonl`／`scripts/news_shock_collect.py --lane presign`（`configs/news_shock.json` の `presign` ブロック・既存レーン不変）→ `data/news_shock/presign_log.jsonl`／採点 `scripts/presign_forward_eval.py`（`configs/presign_forward.json`）→ `data/shortage_presign/forward_eval.jsonl`・`output/shortage_presign/forward_report.md` | Wikipedia= 火曜 09:30（`com.influx.wiki-pv-watch`・plist 新設・**登録はオーナー**）／RSS= 既存 `com.influx.news-shock` 07:20+19:00 の runner に同乗／採点= wiki runner 末尾（週 1）。収集 2026-10-13〜12-11・最終採点 2027-02-24 まで | ⏰（Docker不要） |
| TDnet イベント別プロファイル | 112万件の適時開示から表題で機械分類し「翌営業日始値→20営業日後終値」の実績を §0 の定義のまま測る。**記述測定のみ・台帳不算入・α非消費**（閾値探索やフィルタ探しはしない＝設計材料であって合格ではない） | `scripts/tdnet_event_profile.py` | 手動 | 🖐 |
| 週次インフルエンサー勝率リサーチ（無人週次サイクル） | 凍結34アカウントの直近8日分を収集 →未抽出ツイートの洗い出し →**シグナル抽出は `claude -p`（購読内・API 課金に落ちないよう実行直前に `ANTHROPIC_API_KEY` を unset し `--disallowedTools Write Edit NotebookEdit Bash Agent WebFetch WebSearch` で道具を明示禁止）** →検証つき取り込み（`--mark-processed` で処理済み台帳に印を付け同じツイートを再抽出しない）→採点、までを人手なしで1周する（2026-09-12 P-INF-14 裁定A で P3 仕様へ改修）。**fail-closed**= 凍結リストが34件でない／worklist 作成失敗／抽出JSONが壊れている時は先へ進まず停止し Mac 通知。完了時も「収集n/抽出n/取込n」を通知する | `scripts/research_weekly_launchd.sh`（入口）→ `scripts/research_weekly.py` / `winrate_worklist.py` / `winrate_ingest.py` / `winrate_score.py` → `output/research/`（`signals.jsonl`・`weekly_log.md`・scoreboard） | 土曜09:00（`com.influx.research-weekly`・2026-09-13 ロード） | ⏰🐳 |
| vault ミラー | 当日シグナル・台帳・hash chain を vault へ写す | 上記ジョブに同乗 | 毎朝 | ⏰ |

### 4-1. 定期実行（配管図が正本）

本数・時刻・入口の表と稼働の注意書きは **`docs/pipeline-map.md`（機械生成）** が持つ（2026-08-14 移設・手書き表は腐っていた）。

### 4-3. 前向き検証レーンの対応表（レーン→スクリプト→台帳・2026-08-29 新設＝どのレーンがどこに書くかが分からず台帳を取り違える事故を止める）

| レーン | 実装 | 台帳（書き込み先） |
|---|---|---|
| ペーパートレード（本体） | `scripts/paper_eval.py` / `daily_screen.py`（反発系の分割の偽合図は `paper_eval.flag_split_false_signals` が `split_false_signal` の印を付け、成績表・本日レコメンドから除外して件数を表示・行は消さない＝2026-10-04 `tasks/split_fix_live_lanes.md`。反発系の急落判定は 2026-10-05 から未調整値＝`kpi_round23_signals.SPLIT_SAFE_CUTOVER`） | `data/paper_trades/ledger.jsonl`＋`state.json` |
| ペア（対銘柄） | `scripts/pair_forward_scan.py` | `data/paper_trades/pair_forward_ledger.jsonl` |
| TOB（公開買付） | `scripts/tob_forward_runner.py` | `data/paper_trades/tob_ledger.jsonl`＋`tob_state.json` |
| 反発系の空売り版（2026-10-03 登録・P-INF-23・台帳外α非消費） | `scripts/short_forward_runner.py`（`daily_screen.py` 末尾と早期 return からサブプロセス）・凍結式 `scripts/short_forward_v1_spec.py` | `data/paper_trades/short_forward_ledger.jsonl` |
| 商品価格の発火 | `scripts/price_watch_forward.py`（騰落率は `jq_fetch.split_scale` で発火時の尺度に揃える・分割走査が不完全なら評価を保留・既存の誤評価は `evaluation_correction` 行で訂正＝2026-10-04） | `data/price_watch/forward_log.jsonl`（2026-10-04 訂正: 旧記載 `data/x_price_watch/ledger.jsonl` は X 値上がり検出の台帳で別物） |
| 海外受益カード | `scripts/foreign_forward.py` | `data/price_watch/foreign_forward_log.jsonl`（`skipped_foreign` に除外理由・2026-10-04 実装の `LEDGER_PATH` で訂正）※**対TOPIX前向き台帳には入れない** |
| ニュース供給ショック | `scripts/news_shock_eval.py`（分割補正は価格レーンと同じ `jq_fetch.split_scale`・カレンダーで走査の欠けを検査して保留・既存行は `evaluation_correction`＝2026-10-04。`--report` で成績表を表示＝ v2 の全発火と v3〈掲載 2 日以内〉の 2 表・台帳に書かない＝2026-10-12） | `data/news_shock/news_log.jsonl` |
| 品薄予兆（P-INF-43 b） | `scripts/presign_forward_eval.py`（① の計器= flea_panel / price_universe の値・判定表と合格線は `configs/presign_forward.json`・冪等） | `data/shortage_presign/forward_eval.jsonl`（発火の入力= `data/wiki_pv_watch/ledger.jsonl`・`data/news_shock/presign_log.jsonl`。`news_log.jsonl` には書かない） |
| インフルエンサー（fxnia） | `scripts/fxnia_forward_eval.py` | `data/influencer_candidates/forward/` |
| インフルエンサー（okasira_kanki・2026-08-29 追加・P-INF-07・**2026-11-30 止める**＝アカウントが無くなり 0 件の週が続いた・オーナー「外す」・週の集計は台帳に残る） | 同上（`fxnia_forward_launchd.sh` を `FWD_ACCOUNT/FWD_START/FWD_LABEL` で共用） | `data/influencer_candidates/forward/okasira_kanki.json`・台帳 `output/influencer_candidates/okasira_forward_ledger.tsv`（監視開始 2026-08-30） |

⚠️ **台帳は append-only**（過去行を書き換えない・取り消しも新しい行）。レーンを増やす時はこの表に1行足す。

### 4-2. 走行中の前向きレーン（5本・お金は張っていない）

| レーン | 台帳 | 執行の正本（事前登録） |
|---|---|---|
| S1 TOB収斂 | `data/paper_trades/tob_ledger.jsonl` | `tasks/tob_deal_policy_preregister.md` |
| S2 ペーパー（枠S/F） | `data/paper_trades/ledger.jsonl` | `config/paper_watchlist.json` |
| S3 KPI×KPI ペア | `data/paper_trades/pair_forward_ledger.jsonl` | `tasks/pair_forward_preregister.md` |
| S4 インフルエンサー前向き | `output/influencer_candidates/` 配下 | `tasks/influencer_discovery_preregister.md` |
| S5 反発系の空売り版（記録開始 2026-10-05） | `data/paper_trades/short_forward_ledger.jsonl` | `tasks/short_forward_sellreg_preregister.md` |

## 5. 道具の一覧（何を・どう使っているか）

### A. データ源

| 道具（一般名） | うちでの使い方 | 使い方の癖・なぜ | 置き換えが起きうる部分 |
|---|---|---|---|
| J-Quants API（JPX公式・有料） | 日本株の価格・財務・上場銘柄・カレンダーを `scripts/jq_fetch.py` で取得（**一次データ源**） | 現在の銘柄リストから出発せず**各月末時点でユニバースを組み直す**（サバイバーシップバイアス防止） | 上位プラン昇格（配当補正）／TDnet アドオン（未購入） |
| EDINET API（金融庁・無料） | `scripts/edinet_fetch.py --dataset documents_all` で全件収集・5年バックフィル済み | TDnet スクレイプは**規約実査で不採用**（自動取得を明文で禁じている）→ 無料公式APIへ全面移行 | 有償アドオンでしか取れない開示領域 |
| TDnet インデックス（適時開示） | `scripts/tdnet_index_fetch.py` で寄付前に当日シグナルを判定 | 表題を NFKC正規化→空白除去→**評価順を固定した regex 5段**で凍結。境界ケースの golden test を同梱し sha256 で固定 | 第三者API単一依存を EDINET 副系統で緩和中 |
| 日証金（貸借・逆日歩） | `scripts/jsf_daily_archive.py` で日次アーカイブ | **「取れる時に貯めておく」型**（過去に遡れないので使う予定が立つ前から貯める）。**落ちた種が全部通信の失敗（名前の引き当て・つながらない・時間切れ）の回は、取れた種があっても、5 分おき最大 12 回（約 1 時間）待って最初に落ちた種を HEAD で確かめ、通れば落ちた種だけを取り直す**（Mac の通信が切れた晩の取り損ねで翌朝の点検が FAIL＝7 回〔4 種とも落ちた 4 回・最初の meigara だけ落ちた 3 回。3 回のうち 2 回（07-20・11-05）は始まって 60〜90 秒の切れ、08-20 は予定より 13 分遅れで始まり 22 時過ぎまで通らなかった（Mac の眠りの見込み）〕。取り先は同じ URL を毎日上書きするが、困るのは主に翌朝の点検の不合格の知らせ〔その晩の版が次の回と違う日もある〕・2026-12-01、一部だけ落ちた回へは 12-02 に広げた）。落ちた種に 404 など通信以外の失敗が 1 つでも混ざる回は今までどおり待たない | — |
| e-Stat（生産動態統計・無料） | 無認証DLで「金額÷数量＝実効単価」を機械算出 | 古い .xls を**自作 BIFF8 パーサ**で読む（既存月の突合で検証PASS） | 現在は1系列のみに縮小（受益マッピング不成立） |
| DRAMeXchange / TrendForce | メモリのスポット価格を週次取得し受益カードに結線 | パーサが**4重 fail-closed**（ヘッダ順一致・有効行一意・符号排他・日付近傍窓）。壊れたら黙って通さず止める。2026-09-13 に節（`Last Update` 〜）単位のヘッダ・更新日検査へ変更し、ヘッダ照合は**その行が属する表の中だけ**・更新日は直前の価格表ヘッダ以降だけを見る（DRAM 表と NAND 表で更新日が違うため。⚠️ 敵対的 HTML が別表の見出しを借りる経路は 3-Fix 到達で**既知の限界として据え置き**＝docstring に明記） | 会社側の開示縮小で契約価格が唯一の代理窓という制約 |
| Alpha Vantage（無料枠） | 米国株ウォッチリストの価格取得に採用予定（**APIキー取得待ち**） | キー取得後の最初の作業を「無料枠で本当に取れるか **1リクエストで実測**」と決めてある（推測で設計しない） | Yahoo自動取得・Stooq 迂回は**規約上NGで確定**（迂回策を封じてある） |
| yfinance | 勝率採点・周辺分析でのみ使用 | 本体の検定は J-Quants 側で完結・yfinance は周辺限定 | 米国レーンで Alpha Vantage と役割が重なる |
| X（Twitter）本文の自前収集 | ①価格上昇の兆し `price_watch` ②銘柄言及の抽出 ③インフルエンサーの前向き capture | **クエリを凍結して sha で実効化**（検索語を後から足すと時系列が壊れる）。上限つき・追加は死に筆との入替のみ | 「件数を数える」→「本文を読む」への転換は済 |
| Grok API（xai-sdk） | インフルエンサー候補の発見・シグナル抽出 | `web_fetch` は X.com にハルシネーションを返すため**認証ブラウザ必須**（この1行が教訓の全文＝番号簿が無いため 2026-08-29 に ID `L002` を外した） | 発掘レーン自体が打ち止め＝新規工数ゼロ |

### B. 実行・運用

| 道具 | うちでの使い方 | 使い方の癖・なぜ | 置き換えが起きうる部分 |
|---|---|---|---|
| launchd | 株アルゴ系の定期ジョブ（**本数は書かない**＝正本は `docs/pipeline-map.md` の機械生成表と `launchctl list \| grep com.influx`。2026-08-29 に「8ジョブ」の焼き付けを除去＝§4-1 で正本へ委譲したのに隣で違う数字を持っていた） | ①**登録はユーザーが `!` で手打ち**（セッションUI経由は過去2回とも実行されなかった）②**fail-closed**＝失敗を沈黙させず通知③朝ジョブに `--audit` を相乗りさせ SLA超過で exit 1 | cron / GitHub Actions。※ TCC（フルディスクアクセス）が移行時の論点 |
| runner 共通部品 `scripts/lib/xstock_vnc.sh` | ブラウザ用コンテナ `xstock-vnc` を「使える状態にしてから返す」処理（Docker daemon 待ち→無ければ `up -d` で起こす→暖機→`xstock_notify` での失敗通知）を1箇所に集約。runner は `. lib/xstock_vnc.sh` して `xstock_ensure_ready` を呼ぶだけ | 2026-08-29 に `price_universe_run.sh` / `sedori_trend_run.sh` / `xprice_watch_run.sh` を統合（同じ処理が別々に手書きされ、書き忘れた runner だけが `No such container` で止まった実害）。**新しく手書きしない**／誤復旧の停止・通知の安全化は Codex 2巡の指摘を反映済み | 常駐化（compose `restart:`）＝メモリ 1.79GiB 常時占有で不採用 |
| Docker / compose（`xstock` イメージ） | 依存管理と検定バッチの実行環境 | ホスト `pip install` を禁止し、**依存を足したら requirements.txt →イメージ再ビルド**の順で通す | — |
| Python（pandas / numpy のみ） | 検定・集計の主力 | **ML を意図的に使わない**（重み推定は死んだ型として明示的な禁止事項） | 分類器の導入（現状は禁止側） |
| openpyxl / pypdf / 自作BIFF8 | 月次PDF・xlsx・古い xls の読み取り | **parse_fail を無音にせず要確認リストに出す** | — |
| JSONL の append-only 台帳 | 試行・整理・FDRセル・ペーパー約定・実行証跡 | ①過去行を書き換えない（取り消しも新行・同一キーの最終行が現在状態）②書込み前後で**行数+sha256 を機械照合**し不一致は FATAL ③`fcntl` ロック＋3点照合 | DB化。ただし append-only が統計規律の担保なので同等の不変性保証が要る |
| hash chain | run_log の末尾hashを日次連鎖させ vault へ**別媒体ミラー** | 「自分の成績を後から書き換えられない」ことを自分に証明する仕組み。別媒体に置くのが要点 | — |
| git | 台帳・設定・スクリプトを追跡（生データは untracked） | 意味単位でコミット・`git add -A` 禁止。誤発火の記録を除いた時も「git履歴に原本保全」と明記して消さない | — |
| macOS 通知（osascript） | 朝ジョブ完了・SLA超過・発火を通知 | **方針の正本は `influx-architecture.md` §5 の同行**（2026-08-29 集約・ここには書かない）。株アルゴ固有の点だけ: SLA 超過は `kpi_clock_sla.py` が exit 1 で鳴らす | Slack / LINE |

### C. 判断・レビュー

| 道具 | うちでの使い方 | 使い方の癖・なぜ | 置き換えが起きうる部分 |
|---|---|---|---|
| Claude Code（SubAgent 並列） | 検定の実装・事前登録の起草・使い捨て調査役 | **1 SubAgent 1タスク**。調査系の成果物は `output/research/` に隔離して本線に混ぜない | — |
| Codex MCP（異モデル） | **全ての事前登録に対する敵対レビューの実行役**（GO が出るまで凍結しない） | ①NO-GO を素直に受ける（NO-GO 複数回→GO が常態）②**実装後にもう一度レビュー**（設計GO≠実装GO）③threadId を記録して追跡可能に | 同モデル別文脈のレビュアーAと2体制（片方だけにはしない） |
| 敵対的クロスレビュー（同モデル別文脈 × 異モデル） | 議題を2体に**独立に**解かせ「一致／割れ」に分けて裁定へ上げる | ①相互出力を**共有しない**②統括が片方と同モデルなら「構造的に寄り得る」と自己申告③割れた点だけ1問ずつ出す | — |
| Obsidian（vault） | 司令塔・当日シグナル/台帳のミラー・hash chain の別媒体保存 | **vault は「窓」で正本ではない**（実体SSoTは repo）。hash chain だけは「別媒体」目的で例外的に意味を持つ | Notion / スプレッドシート |
| 事前登録（プレレジ）という作法 | 仮説ごとに節を書き **SHA-256 で凍結してから測る** | 学術のプレレジを個人投資検証に持ち込んでいる。凍結後の変更＝**仮説の放棄**（α消費済みで閉じ、新規登録し直し） | — |

### D. 統計・方法論（偽発見統制）

| 道具 | うちでの使い方 | 使い方の癖・なぜ | 置き換えが起きうる部分 |
|---|---|---|---|
| ホールドアウト法 | 期間を前半 in-sample / 後半ロックに分割 | 開封を**1回で使い切る**運用（実際に1回使い、効果の消滅を確認して棄却）。以後の再開封は禁止 | — |
| 月次ブロック・ブートストラップ | リフト/EV の信頼区間の算出 | **独立試行を仮定した二項CIを使わない**（月次コホートの横断相関・窓の系列相関で実際より狭くなる）。既定の反復数は歴史的比較可能性のため変更しない | — |
| Bonferroni 補正 | 分母＝ `trials.jsonl` の行数 | **分母の後付け圧縮を恒久禁止**（失敗した試行を無かったことにしない）。表示は常に「消費N / 整理済みN」と分母ごと出す | online-FDR への移行は起案されたが**現行FWER維持で決着** |
| BH-FDR / BY 補正 | 一括スクリーニングで発見半期→検証半期 | BH通過・BY非通過のセルは**「統計的発見」と呼ばない**と明文化。FDR の目的を「量産」でなく前向き検証への優先順位付けに限定 | — |
| two-stage estimand（月等ウェイト） | EV を月内平均→グランド平均の2段で出し**片側95%下限**で判定 | 素のプール平均は発火が集中した月に引っ張られるため移行。**過去 verdict へは遡及適用しない** | — |
| イベントスタディ | 全履歴一括で実行 | 「1ヶ月前→2ヶ月前→…」と遡る **walk-back 方式を明示的に不採用**（初期結論が直近地合いの極少サンプルに支配される） | — |
| PIT（point-in-time）実装ルール | 財務は開示日基準・週次信用残は公表日以降・辞書は年次バージョン | 「暗黙の実装判断は再現性と後知恵混入の温床」として、シグナル確定時点・エントリー日・括弧付き論理式を**各KPI仕様書の必須欄**にしている | — |
| 効果量 / 順位相関 / モンテカルロ | 弁別力・勝率とEVの関係・目標到達確率の把握 | いずれも**記述・意思決定用で台帳不算入**（これで合否は決めない）と明記して混入を防ぐ | — |


### 5.1 AI 資産（スキル・コマンド・hook）

> §5 と同じ突合表。**載せるのはこのプロジェクト固有のものだけ**（全プロジェクト共通の資産は環境側の持ち物＝数だけ書き個別列挙しない）。

| 資産 | 種別 | うちでの使い方（1行） | 使い方の癖・なぜそうしているか | 置き換えが起きうる部分 |
|---|---|---|---|---|
| `beneficiary-attribution` | skill(自前) | 「この商品の値上がりで得をするのはどの会社か」を帰属プロトコル v2 の5関門で判定 | **業種名からの推定と後付けの大手挙げを禁止**。判定ルールの正本は `docs/price-watch-universe.md` §0b | — |
| `daily-reco-answer` | skill(自前) | 「今日の推奨銘柄は？」への答え方を固定（社名＋コード併記・正式合格とペーパーを必ず区別） | 回答のブレ（コードだけ返す・所在を書かない）を止めるための型 | — |
| `loop-diagnosis-ledger` | skill(自前) | 「なぜ勝てる株が出てこないのか」の構造診断で、過去に確定した論点を先に出し差分だけ議論する | **毎回ゼロから2モデル議論を始めない**（同じ結論への反復を止める） | — |
| `price-source-onboarding` | skill(自前) | 値上がり検出網に新しい価格系列を1本足す手順 | パーサの落とし穴（列ズレ・0件時の誤採用・存在しないURLが200を返す）を潰すまでが1周 | — |
| `stop-influx-loop-closing.sh` | hook(global・**influx 専用**) | セッション終了時に周回の締めを機械催促する | プロジェクト名が焼き込まれた唯一の hook | 各プロジェクト版の横展開 |
| `research-isolation` / `git-safety-reference` | skill(global) | 探索を main から隔離する型／git 事故の防止 | — | — |

**この表の読み方**: 自前スキル4本はすべて**「AI の答え方・判定の仕方」を固定する型**で、データ処理そのものの自動化ではない。X の活用術で当たるのは「判断の型を機械に守らせる」系。

## 6. 既存正本へのリンク（吸収しない・二重に書かない）

| 情報 | 正本（ファイル） | 所有 |
|---|---|---|
| 目的・成功基準・周回履歴 | `tasks/stock_algo_kpi_loop.md` | リンク先 |
| 合格基準・α体系・ベースレート・pending 規約・入場ゲート・探索prior | `docs/stock-algo-kpi-catalog.md` | リンク先 |
| 合格基準 v2（対TOPIX超過の追加・α_eff 較正とサイズ検証の記録） | `tasks/topix_excess_criterion_v2.md`（凍結 SHA-256 `07e5d787…`）／要約= catalog §6付記V | リンク先 |
| 事前登録（§7-X 節・SHA-256 凍結本文） | 同 catalog §7 ＋ `tasks/*_preregister.md` | リンク先 |
| 試行台帳（Bonferroni 分母の実体） | `data/kpi_trials/trials.jsonl` | リンク先 |
| pending 解消の設計と実行結果 | `tasks/pending_verdict_flow.md` | リンク先 |
| EV estimand v2 の実測 | `tasks/ev_estimand_v2_results.md` | リンク先 |
| レーン別の歩留まり・打切り基準 | `docs/recipe-lanes-portfolio.md` | リンク先 |
| 現在の裁定待ち議題 | `tasks/segment_expansion_review.md` | リンク先 |
| 毎日見る司令塔・進捗ダッシュボード | vault `02_Ai/influx/influx-kpi-cockpit.md` / `influx_ope.md`（⚠️鮮度は §8） | リンク先 |
| **もう1系統（X収集基盤）** | [`influx-architecture.md`](./influx-architecture.md) | リンク先 |
| 検証の回し方の一般則 | グローバル skill `prereg-freeze-cycle` | リンク先 |
| **詳細リファレンス**（環境変数一覧・分類カテゴリ等） | `.claude/docs/architecture.md`（⚠️ モジュール構成・データフロー節は 5/2 停止・X収集寄り） | リンク先 |

## 7. 未反映キュー（機械が積む・人が消す）
- [ ] 2026-09-21 `inventory_discover_iip.py` を更新（この文書への反映を確認）
- [ ] 2026-09-22 `flea_panel_run.sh`、`flea_panel_track.py` を更新（この文書への反映を確認）
- [ ] 2026-09-27 `imp_pilot.py` を更新（この文書への反映を確認）
- [ ] 2026-10-03 `build_shikomi_list.py` を更新（この文書への反映を確認）
- [ ] 2026-10-03 `x_vocab_backfill_eval.py` を更新（この文書への反映を確認）
- [ ] 2026-10-03 `_tmp_x_leadlag_now.py` を更新（この文書への反映を確認）
（空。2026-09-14 の点検で2件を消化＝`fxnia_forward_eval.py`・`fxnia_forward_launchd.sh` は**本書 §4-3 のインフルエンサー前向きレーンに既出**（2026-09-02 の変更は銘柄1件でのゼロ除算修正と、実体が参照しない `ANTHROPIC_API_KEY` の FATAL チェック撤去＝どちらも境界・I/O を変えないので行の追加なし）／`_tmp_dram_chain_returns.py` は `_tmp_*` の使い捨て（§1 Skip 対象）。
2026-08-29 には3件を1件ずつ判定して消化＝内訳: **本書へ反映した** 2本〔`build_trial_fingerprints`→ §4「既試行の重複照合」・`tdnet_event_profile`→ §4「TDnet イベント別プロファイル」〕／**X収集側の対象で本書には載らない** 4本〔`check_metric_contract` `fetch_bookmarks` `x_metrics_lib` `bookmarks_keyword_common` → `influx-architecture.md`〕。
※ 見張りは `scripts/` 全体を見るため両系統の変更がここへ積まれる。積まれたら「本書の対象か」を先に見る。）

## 8. 矛盾・未確定（結論は書かない・移送先だけ）

> 🚚 2026-08-29 に決着済み2項目を落とした（監査 I-37）: 「plan.md 等が株アルゴに触れていない」→ `plan.md`「## 目的」で解消／「vault 表示のずれ3件」→ vault `influx-kpi-cockpit.md` 側で解消済み。**決着したらここから落とし、決着先を1行で指す**。


- **未確定**: repo の定義本数と `launchctl` 登録本数の食い違い（未ロード4本・うち `edinet-tob` は道具表Aで「稼働中」と書かれている）→ 実態と注意書きは `docs/pipeline-map.md` §4 が持つ。棚卸しは influx セッションで
- **未確定**: 「18系統」が指す集合が文書ごとに違う（vault ダッシュボード「毎朝18系統」／`config/paper_watchlist.json` は19件〈observation 17・reference 1・hoos_rejected 1〉／`tasks/segment_expansion_review.md`「前向き接続18本」／`tasks/pending_verdict_flow.md` の `awaiting_forward` 18）。→ どれが正しいかは決めない
- **未確定（2026-09-11 敵対レビュー wf_4a5d7fcd-a17 A#2/#9）**: 道具表 :136「Alpha Vantage 採用予定・APIキー取得待ち」は陳腐化の疑い（`scripts/us_price_fetch.py` 実在・launchd `com.influx.us-watchlist` 登録中・`docs/us-tier1-price-foundation.md:226` は現行の Yahoo 取得を「規約に反する」と確定）／§4-3 :106「ペア（対銘柄）」と :121「S3 KPI×KPI ペア」は同一レーンで呼称不一致（事前登録の実体は KPI×KPI）→ 棚卸しは influx セッションで
- **未確定（2026-09-11 全資産棚卸し・6体）**: :222「us_price_fetch は launchd us-watchlist 登録中」は誤り疑い（`us_watchlist_launchd.sh` が呼ぶのは recollect_account と nia_youtube_rss のみ・`data/us/receipts.jsonl` は 07-26 で停止）／`configs/extensions.enabled.yaml` に退役済み9件が enabled のまま／`config/fdr_sim_spec.draft.json` が FROZEN のまま（起案は 2026-07-22 棄却）／`output/research/` が 07-08 で停止（research-weekly 未ロード）〔**2026-09-12 動きあり**: P-INF-14 裁定 A で research-weekly を P3 仕様へ改修（凍結34・prompt v2・fail-closed）・試走1周で `output/research/` が再稼働（signals +28・scoreboard 19:07 更新）。**launchd `com.influx.research-weekly` は 2026-09-13 にロード済み**（土曜09:00・初回無人実行は 2026-09-19・機能の行は §4「週次インフルエンサー勝率リサーチ」）〕／§4-3 の走行4レーンは pipeline-map §4 の未ロード「4本」と食い違う（実測は3本・edinet-tob はロード済み）→ 棚卸し表= vault reports/influx-kimo-tree-adversarial-review-2026-09-11 §付録
- ✅**確定（2026-08-29 実読・監査 I-38。旧「未確認」2件を実物で解消）**:
  ① **ジョブの成否**: `data/monitoring/run_log.jsonl` は **29行すべて `overall_status: success`**（2026-07-17〜08-28・毎朝スクリーンの記録）。ただし**これは全 launchd ジョブの成否ではない**——第2周 I-5 で `price-universe` が台帳 ✅ のまま 8/17 以降停止していた実測がある（`EVIDENCE` 未登録で mtime fallback）。**`launchctl` の exit 0 も台帳の緑も成否の証明にならず、ジョブ別の証跡（このログのような成功マーカー）を見るのが唯一の確認**。
  ② **`judge()` の5基準（`scripts/kpi_event_study.py:683` 実読）**: `n>=100`／`months_spanned>=24`／**bull・bear 両レジームを跨ぐ**／`lift_ci_low>1.5`／`ev_stop8>=+3%/月`／`avg_monthly_n>=5` の**6条件すべて**を満たして `in_sample_pass_candidate`（最終合格は holdout 確認後・§6プロトコル3⑤）。**Bonferroni 分母（`scripts/kpi_bonferroni_check.py:55,82` 実読）**: `trials.jsonl` の**非空行数**が正本（重複・縮退の注記行も含める＝保守側）で、`ci_level = 1 - 0.05/n_trials`。
- **参考（矛盾ではない）**: `scripts/unified_shadow_eval.py` は未実装＝ `tasks/unified_shadow_portfolio_preregister.md` の「Codex GO 後に着手」通りの状態
