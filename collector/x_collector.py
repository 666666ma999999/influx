"""
X投稿収集クラス
安全なブラウザ自動化による投稿収集
"""

from playwright.sync_api import sync_playwright, Page, BrowserContext
import time
import random
import json
import re
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional

from .config import COLLECTION_SETTINGS, PROFILE_PATH, OUTPUT_DIR
from .exceptions import CookieExpiredError
from . import x_account_guard as guard  # @twittora_ を守る止め（P-ENV-335 §9・2026-11-29）
from collector.logger import get_logger
from dataclasses import dataclass

logger = get_logger(__name__)


@dataclass
class CollectionResult:
    """収集結果を表すデータクラス"""
    tweets: list
    status: str           # "success", "blocked", "error", "login_required"
    error_type: str = ""
    error_message: str = ""
    collected_count: int = 0


class SafeXCollector:
    """
    安全なX投稿収集クラス

    特徴:
    - 手動ログイン済みプロファイルを使用
    - 人間らしいアクセスパターン
    - 週1-2回程度の使用を想定
    """

    def __init__(self, profile_path: str = PROFILE_PATH, shared_collected_urls: set = None):
        """
        Args:
            profile_path: ログイン済みブラウザプロファイルのパス
            shared_collected_urls: 外部から注入する重複排除セット（Noneで従来動作）
        """
        self.profile_path = Path(profile_path).resolve()
        self.tweets: List[Dict] = []
        self.collected_urls: set = shared_collected_urls if shared_collected_urls is not None else set()
        self.settings = COLLECTION_SETTINGS
        self._shared_mode = shared_collected_urls is not None

    def _load_cookies(self) -> List[Dict]:
        """保存済みCookieを読み込む（暗号化対応）。

        Raises:
            CookieExpiredError: cookies.json が存在しない／空の場合。
        """
        from collector.cookie_crypto import load_cookies_or_raise
        return load_cookies_or_raise(self.profile_path / "cookies.json")

    def collect(
        self,
        search_url: str,
        max_scrolls: int = None,
        group_name: str = "unknown",
        stop_after_empty: int = 3
    ) -> CollectionResult:
        """
        検索URLから投稿を収集（動的終了判定付き）

        Args:
            search_url: X検索URL
            max_scrolls: 最大スクロール回数（省略時は設定値を使用）
            group_name: グループ名（ログ用）
            stop_after_empty: 新規0件が連続N回で終了（デフォルト3）

        Returns:
            CollectionResult: 収集結果
        """
        if max_scrolls is None:
            max_scrolls = self.settings["max_scrolls"]

        self.tweets = []
        if not self._shared_mode:
            self.collected_urls = set()

        print(f"\n{'='*60}")
        print(f"収集開始: {group_name}")
        print(f"URL: {search_url[:80]}...")
        print(f"最大スクロール: {max_scrolls}回")
        print(f"動的終了: 新規0件が{stop_after_empty}回連続で終了")
        print(f"{'='*60}\n")

        # 守りの札があれば開かない（警告・ロック・本人確認・CAPTCHA の後は C の自動を全部止める＝企画 §9）
        st = guard.read_stop()
        if st is not None:
            msg = f"守りの札があるので開かない: {st.get('kind_ja') or st.get('kind')}（{st.get('at', '?')}）"
            print(f"X_GUARD_STOPPED {msg}")
            return CollectionResult(tweets=[], status="blocked", error_type="guard_stop", error_message=msg)

        # Cookieファイルを確認
        cookies = self._load_cookies()
        if cookies:
            print(f"保存済みCookieを読み込みました ({len(cookies)}個)")

        with sync_playwright() as p:
            # 通常のブラウザを起動してCookieを適用
            browser = p.chromium.launch(
                headless=False,  # 必ず画面表示
            )

            context = browser.new_context(
                viewport={"width": 1280, "height": 900},
                locale="ja-JP",
                timezone_id="Asia/Tokyo",
            )

            # Cookieを適用
            if cookies:
                context.add_cookies(cookies)

            try:
                page = context.new_page()

                # ページ読み込み
                print("ページを開いています...")
                try:
                    page.goto(search_url, wait_until="domcontentloaded")
                except Exception as goto_err:
                    error_type = self._classify_error(str(goto_err))
                    if error_type:
                        logger.warning("ブロック検知", extra={"extra_data": {"error_type": error_type, "url": search_url, "phase": "goto", "detail": str(goto_err)}})
                        return CollectionResult(
                            tweets=[], status="blocked",
                            error_type=error_type, error_message=str(goto_err)
                        )
                    raise

                # ツイートカード読み込みリトライ（指数バックオフ）
                max_retries = 3
                tweet_loaded = False
                for retry in range(max_retries + 1):
                    try:
                        page.wait_for_selector('[data-testid="tweet"]', timeout=30000)
                        tweet_loaded = True
                        break
                    except Exception as e:
                        if retry < max_retries:
                            backoff = 10 * (2 ** retry)  # 10, 20, 40秒
                            print(f"\n⚠️  ツイートカード読み込み失敗 - {backoff}秒後にリトライ ({retry+1}/{max_retries})")
                            time.sleep(backoff)
                            try:
                                page.reload(wait_until="domcontentloaded")
                            except Exception as reload_err:
                                error_type = self._classify_error(str(reload_err))
                                if error_type:
                                    logger.warning("ブロック検知", extra={"extra_data": {"error_type": error_type, "url": search_url, "phase": "reload", "detail": str(reload_err)}})
                                    return CollectionResult(
                                        tweets=self.tweets, status="blocked",
                                        error_type=error_type, error_message=str(reload_err),
                                        collected_count=len(self.tweets)
                                    )
                                raise
                        else:
                            print(f"\n⚠️  ツイートカードの読み込みタイムアウト（{max_retries}回リトライ後）- 検索結果が0件の可能性")

                # 初期読み込み待機
                self._human_wait(3, 5)

                # 警告・ロック・本人確認・CAPTCHA の画面なら札を書いて止める（XAccountDanger）
                guard.check_page(page, "x_collector")

                # ログイン状態確認
                if not self._check_login_status(page):
                    logger.warning("ログイン未確認", extra={"extra_data": {"url": search_url, "action": "scripts/import_chrome_cookies.py で Chrome から Cookie を抽出してください（refresh-x-cookies スキル参照）"}})
                    # 続く口座（次の台本の起動も含む）でも戻らなければ札（1 口座だけで後で戻った時は止めない）
                    guard.note_target("x_collector", group_name, True, page.url or search_url)
                    raise CookieExpiredError.login_redirect(page.url or search_url)

                guard.note_target("x_collector", group_name, False)
                logger.info("ログイン確認OK", extra={"extra_data": {"url": search_url}})

                # 動的終了判定用カウンター
                consecutive_empty = 0

                # スクロールして投稿を収集
                for i in range(max_scrolls):
                    print(f"スクロール {i+1}/{max_scrolls} ", end="")

                    # 現在表示されているツイートを収集
                    new_count = self._collect_visible_tweets(page)
                    print(f"(+{new_count}件, 合計{len(self.tweets)}件)", end="")

                    # 動的終了判定
                    if new_count == 0:
                        consecutive_empty += 1
                        print(f" [空{consecutive_empty}/{stop_after_empty}]", end="")

                        # 初回スクロールで0件の場合は警告
                        if i == 0:
                            print(f"\n⚠️  WARNING: 初回スクロールで検索結果0件 - URL: {search_url[:100]}...")
                            print(f"    min_faves フィルタ条件が厳しすぎるか、ページ読み込みに失敗した可能性があります", end="")
                        if consecutive_empty >= stop_after_empty:
                            print(f"\n\n[終了] 新規0件が{stop_after_empty}回連続のため収集終了")
                            break
                    else:
                        consecutive_empty = 0  # リセット

                    print()  # 改行

                    # 最後のスクロールでなければ待機
                    if i < max_scrolls - 1:
                        # 人間らしいスクロール
                        self._human_scroll(page)

                        # 人間らしい待機
                        self._human_wait(
                            self.settings["min_wait_sec"],
                            self.settings["max_wait_sec"]
                        )

                        # 途中で読むような動作
                        if random.random() < self.settings["reading_probability"]:
                            self._simulate_reading(page)

            except CookieExpiredError:
                raise
            except guard.XAccountDanger as e:
                logger.warning("警告の画面で停止", extra={"extra_data": {"kind": e.kind, "url": e.url}})
                return CollectionResult(
                    tweets=self.tweets, status="blocked",
                    error_type=f"guard_{e.kind}", error_message=str(e),
                    collected_count=len(self.tweets)
                )
            except Exception as e:
                error_str = str(e)
                error_type = self._classify_error(error_str)
                if error_type:
                    logger.warning("ブロック検知", extra={"extra_data": {"error_type": error_type, "url": search_url, "phase": "collect", "detail": error_str}})
                    return CollectionResult(
                        tweets=self.tweets, status="blocked",
                        error_type=error_type, error_message=error_str,
                        collected_count=len(self.tweets)
                    )
                logger.error("収集中にエラーが発生", extra={"extra_data": {"url": search_url, "detail": str(e)}})

            finally:
                context.close()
                browser.close()

        print(f"\n収集完了: {len(self.tweets)}件")
        return CollectionResult(
            tweets=self.tweets, status="success",
            collected_count=len(self.tweets)
        )

    def _check_login_status(self, page: Page) -> bool:
        """ログイン状態を確認"""
        try:
            # ログインしていればホームリンクやアカウントメニューが存在
            page.wait_for_selector(
                '[data-testid="SideNav_AccountSwitcher_Button"], [data-testid="AppTabBar_Home_Link"]',
                timeout=5000
            )
            return True
        except Exception:
            return False

    def _human_wait(self, min_sec: float, max_sec: float):
        """人間らしいランダム待機"""
        wait_time = random.uniform(min_sec, max_sec)
        time.sleep(wait_time)

    def _human_scroll(self, page: Page):
        """人間らしいスクロール"""
        scroll_amount = random.randint(
            self.settings["scroll_min"],
            self.settings["scroll_max"]
        )

        # 滑らかにスクロール
        steps = random.randint(3, 6)
        for _ in range(steps):
            page.mouse.wheel(0, scroll_amount // steps)
            time.sleep(random.uniform(0.1, 0.3))

    def _simulate_reading(self, page: Page):
        """記事を読んでいるような動作"""
        print("  (読み込み中...)", end="", flush=True)

        # 長めの停止
        time.sleep(random.uniform(
            self.settings["reading_min_sec"],
            self.settings["reading_max_sec"]
        ))

        # マウスを動かす
        page.mouse.move(
            random.randint(100, 800),
            random.randint(100, 600)
        )
        print(" 完了")

    def _collect_visible_tweets(self, page: Page) -> int:
        """
        表示中のツイートを収集

        Returns:
            新規収集件数
        """
        new_count = 0

        try:
            tweet_cards = page.query_selector_all('[data-testid="tweet"]')

            for card in tweet_cards:
                tweet_data = self._parse_tweet_card(card)

                if tweet_data and tweet_data['url'] not in self.collected_urls:
                    self.tweets.append(tweet_data)
                    self.collected_urls.add(tweet_data['url'])
                    new_count += 1

        except Exception as e:
            print(f"\n  [警告] ツイート収集中にエラー: {e}")

        return new_count

    def _parse_tweet_card(self, card) -> Optional[Dict]:
        """
        ツイートカードをパース

        Returns:
            パース結果の辞書、失敗時はNone
        """
        try:
            # ユーザー名
            user_elem = card.query_selector('[data-testid="User-Name"]')
            username_text = user_elem.inner_text() if user_elem else ""

            # @usernameを抽出
            username_match = re.search(r'@(\w+)', username_text)
            username = username_match.group(1) if username_match else ""

            # 表示名（@の前の部分）
            display_name = username_text.split('@')[0].strip() if '@' in username_text else username_text

            # ツイート本文
            text_elem = card.query_selector('[data-testid="tweetText"]')
            text = text_elem.inner_text() if text_elem else ""

            # ツイートURL
            link_elems = card.query_selector_all('a[href*="/status/"]')
            tweet_url = ""
            for link in link_elems:
                href = link.get_attribute('href')
                if href and '/status/' in href:
                    tweet_url = href
                    break

            if not tweet_url:
                return None

            # フルURLに変換
            if tweet_url.startswith('/'):
                tweet_url = f"https://twitter.com{tweet_url}"

            # 投稿時間（あれば）
            time_elem = card.query_selector('time')
            posted_at = time_elem.get_attribute('datetime') if time_elem else None

            # いいね数（表示されていれば）
            like_elem = card.query_selector('[data-testid="like"] span span')
            like_count = None
            if like_elem:
                like_text = like_elem.inner_text()
                like_count = self._parse_count(like_text)

            # リツイート数
            retweet_elem = card.query_selector('[data-testid="retweet"] span span')
            retweet_count = None
            if retweet_elem:
                retweet_text = retweet_elem.inner_text()
                retweet_count = self._parse_count(retweet_text)

            # リプライ数
            reply_elem = card.query_selector('[data-testid="reply"] span span')
            reply_count = None
            if reply_elem:
                reply_text = reply_elem.inner_text()
                reply_count = self._parse_count(reply_text)

            return {
                'username': username,
                'display_name': display_name,
                'text': text,
                'url': tweet_url,
                'posted_at': posted_at,
                'like_count': like_count,
                'retweet_count': retweet_count,
                'reply_count': reply_count,
                'collected_at': datetime.now().isoformat()
            }

        except Exception as e:
            return None

    def _parse_count(self, text: str) -> Optional[int]:
        """
        数値文字列をパース（1.2K, 2.3M など対応）
        """
        if not text:
            return None

        text = text.strip().upper()

        try:
            if 'K' in text:
                return int(float(text.replace('K', '')) * 1000)
            elif 'M' in text:
                return int(float(text.replace('M', '')) * 1000000)
            else:
                # カンマ除去
                return int(text.replace(',', ''))
        except (ValueError, TypeError):
            return None

    def _classify_error(self, error_str: str) -> str:
        """
        エラー文字列からブロック種別を判定

        Args:
            error_str: エラーメッセージ文字列

        Returns:
            ブロック種別文字列。ブロックでない場合は空文字
        """
        from .config import BLOCK_ERROR_PATTERNS
        error_upper = error_str.upper()
        for pattern in BLOCK_ERROR_PATTERNS:
            if pattern.upper() in error_upper:
                return pattern
        return ""

    def save_to_json(self, filename: str = None, output_dir: str = OUTPUT_DIR):
        """
        結果をJSONで保存

        Args:
            filename: ファイル名（省略時は日時から自動生成）
            output_dir: 出力ディレクトリ
        """
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"tweets_{timestamp}.json"

        filepath = output_path / filename

        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(self.tweets, f, ensure_ascii=False, indent=2)

        print(f"保存完了: {filepath} ({len(self.tweets)}件)")
        return filepath

    def save_to_csv(self, filename: str = None, output_dir: str = OUTPUT_DIR):
        """
        結果をCSVで保存

        Args:
            filename: ファイル名（省略時は日時から自動生成）
            output_dir: 出力ディレクトリ
        """
        import csv

        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"tweets_{timestamp}.csv"

        filepath = output_path / filename

        if not self.tweets:
            print("保存するツイートがありません")
            return None

        fieldnames = list(self.tweets[0].keys())

        with open(filepath, 'w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(self.tweets)

        print(f"保存完了: {filepath} ({len(self.tweets)}件)")
        return filepath


def collect_all_groups(
    groups: List[str] = None,
    max_scrolls: int = 10,
    profile_path: str = PROFILE_PATH
) -> Dict[str, List[Dict]]:
    """
    複数グループをまとめて収集

    Args:
        groups: 収集するグループ名のリスト（省略時は全グループ）
        max_scrolls: 各グループのスクロール回数
        profile_path: プロファイルパス

    Returns:
        グループ名をキーとした収集結果
    """
    from .config import SEARCH_URLS, INFLUENCER_GROUPS

    if groups is None:
        groups = list(SEARCH_URLS.keys())

    collector = SafeXCollector(profile_path=profile_path)
    results = {}

    for group_key in groups:
        if group_key not in SEARCH_URLS:
            print(f"[警告] 不明なグループ: {group_key}")
            continue

        group_info = INFLUENCER_GROUPS.get(group_key, {})
        group_name = group_info.get('name', group_key)

        search_urls = SEARCH_URLS[group_key]

        tweets = []
        for idx, search_url in enumerate(search_urls):
            # 同一グループ内の2番目以降のURL処理前に15-30秒待機
            if idx > 0:
                wait_sec = random.uniform(15, 30)
                print(f"\n次のURL処理まで {wait_sec:.0f}秒 待機中...")
                time.sleep(wait_sec)

            sub_name = f"{group_key} ({group_name})"
            if len(search_urls) > 1:
                sub_name += f" [{idx + 1}/{len(search_urls)}]"
            result = collector.collect(
                search_url=search_url,
                max_scrolls=max_scrolls,
                group_name=sub_name
            )
            tweets.extend(result.tweets)

        # グループ情報を各ツイートに追加
        for tweet in tweets:
            tweet['group'] = group_key
            tweet['is_contrarian'] = group_info.get('is_contrarian', False)

        results[group_key] = tweets

        # グループ間で長めの待機
        if group_key != groups[-1]:
            wait_time = random.uniform(30, 60)
            print(f"\n次のグループまで {wait_time:.0f}秒 待機...")
            time.sleep(wait_time)

    return results
