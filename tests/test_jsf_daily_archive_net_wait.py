"""日証金の日次取り込み `scripts/jsf_daily_archive.py` の「通信の切れた晩の待ち」の試験（unittest・ネット不要）。

2026-12-01 追加・12-02 に広げた決まり: その回に落ちたデータセットが 1 つ以上あり、落ちたものが全部通信の失敗
（名前の引き当て・つながらない・時間切れ）の時は、取れたものがあっても、5 分おき最大 12 回（約 1 時間）待って
最初に落ちたものの URL を 1 回だけ軽く確かめ（HEAD）、通れば落ちたものだけを取り直す。
確かめる事:
  (a) 全部が通信の失敗 → 待ってやり直して通る（翌朝の点検 kpi_clock_sla.check_archive_log も通る）
  (b) 全部が通信の失敗のまま → 決めた回数（既定 12）で止まり、今までどおり error・終了コード 1（点検は FAIL のまま）
  (c) 一部だけ通信の失敗（取れた種がある）→ 待って、落ちた種だけ取り直す（取れた種は取り直さない・確かめは最初に
      落ちた種の URL・取り直しでまだ落ちている種だけ待ちを続ける・上限まで続けば net_giveup で終了 0）
  (d) 通信以外の失敗（404 など）→ 待たない（通信の失敗と混ざった回も、取れた種がある回も待たない）
ほか: 取り直しがまた全部通信の失敗なら残りの回数で待ち続ける／環境変数で待ちを短くできる／0 回なら今までどおり／
通信が正常な晩は待たない／--probe は何も書かない／通信の失敗の見分け。urlopen を偽物にし、本物の名前の引き当てと
接続は呼ばれたら落とす（ネットにつながない）。時刻は取り損ねた晩（2026-11-30 19:30 JST）に固定する。
実行: docker compose run --rm -v "$PWD/tests:/app/tests" xstock python -m unittest tests.test_jsf_daily_archive_net_wait -v
"""
from __future__ import annotations

import datetime
import errno
import io
import json
import os
import socket
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import jsf_daily_archive as jda  # noqa: E402
import kpi_clock_sla  # noqa: E402

RUN_AT = datetime.datetime(2026, 11, 30, 19, 30, 4, tzinfo=jda.JST)  # 取り損ねた晩（月曜）
NEXT_MORNING = datetime.date(2026, 12, 1)  # 翌朝の点検の日
ALL = sorted(jda.DATASETS)
DNS_ERROR = socket.gaierror(8, "nodename nor servname provided, or not known")


class FakeResp:
    def __init__(self, body: bytes = b"", status: int = 200):
        self._body = body
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def csv_body(dataset: str, day: datetime.date) -> bytes:
    """取り先の CSV の形（CP932・CRLF・ダブルクォート囲み）を最小限でまねる。"""
    if dataset == "zandaka":
        rows = ['"申込日","コード","銘柄名"', f'"{day:%Y/%m/%d}","1301","極洋"']
    elif dataset in ("shina", "meigara"):
        rows = ['"テスト用の表題"', '"貸借申込日","コード"', f'"{day:%Y%m%d}","1301"']
    else:  # seigenichiran（日付列なし）
        rows = ['"制限措置一覧"', '"コード","銘柄名"', '"1301","極洋"']
    return ("\r\n".join(rows) + "\r\n").encode("cp932")


class FakeNet:
    """urlopen の偽物。GET と HEAD に決まった筋書きで答える（本物のネットには出ない）。

    head_ok: HEAD への答えの並び（True=取り先が 200 で答える／False=名前の引き当ての失敗）。尽きたら False。
    get_ok_after: HEAD が何回通ったら GET が通るか（0=最初から通る・None=ずっと通らない）。
    offline_until: データセットごとの get_ok_after（{"meigara": 1}＝meigara だけ HEAD が 1 回通るまで GET が
        名前の引き当てで落ちる。ここに無いデータセットは get_ok_after に従う）。
    dns_fail: いつも名前の引き当てで落とすデータセット。http404: いつも 404 で落とすデータセット。
    """

    def __init__(self, head_ok=(), get_ok_after=None, dns_fail=(), http404=(), offline_until=None):
        self.head_ok = list(head_ok)
        self.get_ok_after = get_ok_after
        self.offline_until = dict(offline_until or {})
        self.dns_fail = set(dns_fail)
        self.http404 = set(http404)
        self.heads_passed = 0
        self.calls: list[tuple[str, str]] = []

    def __call__(self, req, timeout=None):
        dataset = req.full_url.rsplit("/", 1)[-1].replace(".csv", "")
        method = req.get_method()
        self.calls.append((method, dataset))
        if method == "HEAD":
            if self.head_ok and self.head_ok.pop(0):
                self.heads_passed += 1
                return FakeResp(status=200)
            raise urllib.error.URLError(DNS_ERROR)
        if dataset in self.http404:
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", None, None)
        if dataset in self.offline_until:
            online = self.heads_passed >= self.offline_until[dataset]
        else:
            online = self.get_ok_after is not None and self.heads_passed >= self.get_ok_after
        if dataset in self.dns_fail or not online:
            raise urllib.error.URLError(DNS_ERROR)
        return FakeResp(csv_body(dataset, RUN_AT.date()))

    def count(self, method: str, dataset=None) -> int:
        return sum(1 for m, d in self.calls if m == method and (dataset is None or d == dataset))

    def gets_by_dataset(self) -> dict:
        """データセットごとの GET の回数（取り先への要求の数＝取れた種を取り直していない事の確かめ）。"""
        return {d: self.count("GET", d) for d in ALL}

    def heads(self) -> list:
        """HEAD（確かめ）を送った先の並び。"""
        return [d for m, d in self.calls if m == "HEAD"]


class NetWaitTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        data_root = root / "data" / "jsf"
        self.log_path = data_root / "archive_log.jsonl"
        self.sleeps: list[float] = []
        self.net_touched: list = []
        for p in (
            mock.patch.object(jda, "PROJECT_ROOT", root),
            mock.patch.object(jda, "DATA_ROOT", data_root),
            mock.patch.object(jda, "LOG_PATH", self.log_path),
            mock.patch.object(kpi_clock_sla, "PROJECT_ROOT", root),
            mock.patch.object(jda, "now_jst", return_value=RUN_AT),
            mock.patch.object(jda.time, "sleep", side_effect=self.sleeps.append),
            # 本物の名前の引き当てと接続は呼ばれたら落とす（偽物の urlopen を素通りしてネットに出ない事の保証）
            mock.patch.object(socket, "getaddrinfo", side_effect=self._net_guard),
            mock.patch.object(socket, "create_connection", side_effect=self._net_guard),
            mock.patch.dict(os.environ),  # JSF_NET_WAIT_* を外した素の環境で回す（終われば元に戻る）
        ):
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop("JSF_NET_WAIT_SECONDS", None)
        os.environ.pop("JSF_NET_WAIT_MAX", None)

    def _net_guard(self, *args, **kwargs):
        self.net_touched.append(args)
        raise AssertionError(f"本物のネットに出ようとした: {args!r}")

    def run_main(self, net: FakeNet, *argv: str) -> int:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(jda.urllib.request, "urlopen", side_effect=net), \
                redirect_stdout(out), redirect_stderr(err):
            rc = jda.main(list(argv))
        self.stdout = out.getvalue()
        self.assertEqual(self.net_touched, [], "本物のネットに出ようとした")
        return rc

    def records(self) -> list[dict]:
        with open(self.log_path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def dataset_records(self) -> list[dict]:
        return [r for r in self.records() if r["dataset"] is not None]

    def last_by_dataset(self) -> dict:
        """データセットごとの最後の行（点検 kpi_clock_sla と同じ読み方）。"""
        return {r["dataset"]: r for r in self.dataset_records()}

    def net_wait_failed(self) -> list:
        """net_wait の行ごとの落ちた種の並び（"failed"）。"""
        return [r["failed"] for r in self.records() if r["status"] == "net_wait"]

    def net_events(self) -> list[str]:
        return [r["status"] for r in self.records() if r["dataset"] is None and r["status"] != "run_start"]

    def net_sleeps(self) -> list[float]:
        """待ちの秒だけ（取り込みの中の 20 秒おきの 4 回試行は除く）。"""
        return [s for s in self.sleeps if s != jda.RETRY_INTERVAL_SECONDS]

    # ---- (a)〜(d) ----

    def test_a_all_network_fail_then_recovers(self):
        """(a) 全部が通信の失敗 → 待って 1 件確かめ、通ったら全部を取り直して通る。翌朝の点検も通る。"""
        net = FakeNet(head_ok=[False, True], get_ok_after=1)
        rc = self.run_main(net, "--net-wait-seconds", "0.01")
        self.assertEqual(rc, 0)
        self.assertEqual(self.net_events(), ["net_wait", "net_probe_fail", "net_wait", "net_recovered"])
        self.assertEqual(self.net_sleeps(), [0.01, 0.01])
        recs = self.dataset_records()
        self.assertEqual(
            [(r["dataset"], r["status"], r["error_kind"]) for r in recs[:4]],
            [(d, "error", "network") for d in ALL],
        )
        self.assertEqual([(r["dataset"], r["status"], r["round"]) for r in recs[4:]], [(d, "saved", 2) for d in ALL])
        for r in recs[4:]:
            self.assertTrue((jda.PROJECT_ROOT / r["file"]).exists(), r["file"])
        self.assertEqual(net.count("HEAD"), 2)
        self.assertEqual(net.count("GET"), 4 * 4 + 4)  # 1 巡目は 4 種×4 試行・取り直しは 4 種×1 回
        self.assertIn("[net]", self.stdout)
        res = kpi_clock_sla.check_archive_log(NEXT_MORNING)
        self.assertTrue(res.ok, res.detail)

    def test_b_all_network_fail_gives_up_after_max(self):
        """(b) 全部が通信の失敗のまま → 既定の 12 回で止まり、今までどおり error・終了コード 1（点検も FAIL のまま）。"""
        self.assertEqual((jda.NET_WAIT_SECONDS, jda.NET_WAIT_MAX), (300, 12))
        net = FakeNet()
        rc = self.run_main(net, "--net-wait-seconds", "0")
        self.assertEqual(rc, 1)
        events = self.net_events()
        self.assertEqual(events, ["net_wait", "net_probe_fail"] * 12 + ["net_giveup"])
        self.assertEqual(self.net_sleeps(), [0.0] * 12)
        recs = self.dataset_records()
        self.assertEqual(len(recs), 4)  # 取り直しは無い
        self.assertTrue(all(r["status"] == "error" and r["error_kind"] == "network" for r in recs))
        self.assertEqual((net.count("HEAD"), net.count("GET")), (12, 16))
        giveup = self.records()[-1]
        self.assertEqual((giveup["attempt"], giveup["max_attempts"]), (12, 12))
        self.assertIn("Errno 8", giveup["error"])
        self.assertFalse(kpi_clock_sla.check_archive_log(NEXT_MORNING).ok)

    def test_c_partial_network_failure_retries_only_failed(self):
        """(c) 最初の meigara だけ通信の失敗（07-20・08-20・11-05 の晩の形）→ 待って meigara の URL を確かめ、通ったら
        meigara だけ取り直す（取れた 3 種は取り直さない）。終了 0・種ごとの最後の行が全部取れた・翌朝の点検も通る。"""
        net = FakeNet(head_ok=[True], get_ok_after=0, offline_until={"meigara": 1})
        rc = self.run_main(net, "--net-wait-seconds", "0.01")
        self.assertEqual(rc, 0)
        self.assertEqual(self.net_events(), ["net_wait", "net_recovered"])
        self.assertEqual(self.net_sleeps(), [0.01])
        self.assertEqual(self.net_wait_failed(), [["meigara"]])
        self.assertEqual(net.heads(), ["meigara"])
        # 1 巡目は meigara 4 試行＋3 種 1 回ずつ・取り直しは meigara 1 回だけ
        self.assertEqual(net.gets_by_dataset(), {"meigara": 4 + 1, "seigenichiran": 1, "shina": 1, "zandaka": 1})
        rows = [(r["dataset"], r["status"], r.get("round")) for r in self.dataset_records()]
        self.assertEqual(rows, [("meigara", "error", None)] + [(d, "saved", None) for d in ALL[1:]] + [("meigara", "saved", 1)])
        self.assertEqual({d: r["status"] for d, r in self.last_by_dataset().items()}, {d: "saved" for d in ALL})
        self.assertIn("落ちた 1 種（meigara）が全部通信の失敗", self.stdout)
        self.assertIn("落ちた 1 種（meigara）だけ取り直す", self.stdout)
        res = kpi_clock_sla.check_archive_log(NEXT_MORNING)
        self.assertTrue(res.ok, res.detail)

    def test_c_partial_network_failure_gives_up_after_max(self):
        """(c) 一部だけの通信の失敗が上限まで続く → 既定の 12 回で net_giveup。取れた種があるので終了 0（点検は FAIL のまま）。"""
        net = FakeNet(get_ok_after=0, dns_fail={"meigara"})
        rc = self.run_main(net, "--net-wait-seconds", "0")
        self.assertEqual(rc, 0)
        self.assertEqual(self.net_events(), ["net_wait", "net_probe_fail"] * 12 + ["net_giveup"])
        self.assertEqual(self.net_sleeps(), [0.0] * 12)
        self.assertEqual(self.net_wait_failed(), [["meigara"]] * 12)
        self.assertEqual(net.heads(), ["meigara"] * 12)
        self.assertEqual(net.gets_by_dataset(), {"meigara": 4, "seigenichiran": 1, "shina": 1, "zandaka": 1})
        self.assertEqual(len(self.dataset_records()), 4)  # 確かめが通らないので取り直しは無い
        giveup = self.records()[-1]
        self.assertEqual((giveup["status"], giveup["attempt"], giveup["max_attempts"]), ("net_giveup", 12, 12))
        self.assertIn("Errno 8", giveup["error"])
        self.assertIn("落ちた 1 種（meigara）は error のまま終える", self.stdout)
        self.assertFalse(kpi_clock_sla.check_archive_log(NEXT_MORNING).ok)

    def test_c_all_fail_then_two_recover_waits_for_the_rest(self):
        """(c) 4 種とも通信の失敗 → 1 回目の取り直しで 2 種（meigara・seigenichiran）取れ、2 種（shina・zandaka）はまだ
        通信の失敗 → その 2 種だけ待ちを続け（確かめは shina の URL）、2 回目で取れる。終了 0・翌朝の点検も通る。"""
        net = FakeNet(head_ok=[True, True], offline_until={"meigara": 1, "seigenichiran": 1, "shina": 2, "zandaka": 2})
        rc = self.run_main(net, "--net-wait-seconds", "0.01")
        self.assertEqual(rc, 0)
        self.assertEqual(self.net_events(), ["net_wait", "net_recovered", "net_wait", "net_recovered"])
        self.assertEqual(self.net_wait_failed(), [ALL, ["shina", "zandaka"]])
        self.assertEqual(net.heads(), ["meigara", "shina"])
        self.assertEqual(net.gets_by_dataset(), {"meigara": 4 + 1, "seigenichiran": 4 + 1, "shina": 4 + 4 + 1, "zandaka": 4 + 4 + 1})
        rows = [(r["dataset"], r["status"], r.get("round")) for r in self.dataset_records()]
        self.assertEqual(rows[:4], [(d, "error", None) for d in ALL])
        self.assertEqual(rows[4:], [
            ("meigara", "saved", 1), ("seigenichiran", "saved", 1), ("shina", "error", 1), ("zandaka", "error", 1),
            ("shina", "saved", 2), ("zandaka", "saved", 2),
        ])
        self.assertEqual({d: r["status"] for d, r in self.last_by_dataset().items()}, {d: "saved" for d in ALL})
        res = kpi_clock_sla.check_archive_log(NEXT_MORNING)
        self.assertTrue(res.ok, res.detail)

    def test_c_probe_goes_to_first_failed_dataset(self):
        """(c) 確かめ（HEAD）は最初に落ちた種の URL に送る（取れた meigara ではなく、最初に落ちた seigenichiran）。"""
        net = FakeNet(head_ok=[True], get_ok_after=0, offline_until={"seigenichiran": 1, "zandaka": 1})
        rc = self.run_main(net, "--net-wait-seconds", "0.01")
        self.assertEqual(rc, 0)
        self.assertEqual(net.heads(), ["seigenichiran"])
        self.assertEqual(self.net_wait_failed(), [["seigenichiran", "zandaka"]])
        self.assertEqual(net.gets_by_dataset(), {"meigara": 1, "seigenichiran": 4 + 1, "shina": 1, "zandaka": 4 + 1})
        self.assertIn("1 件（seigenichiran）だけ確かめる", self.stdout)
        self.assertEqual({d: r["status"] for d, r in self.last_by_dataset().items()}, {d: "saved" for d in ALL})

    def test_d_non_network_failure_does_not_wait(self):
        """(d) 通信以外の失敗（全部 404）→ 待たずに今までどおり error・終了コード 1。"""
        net = FakeNet(get_ok_after=0, http404=set(ALL))
        rc = self.run_main(net, "--net-wait-seconds", "0.01")
        self.assertEqual(rc, 1)
        self.assertEqual(self.net_events(), [])
        self.assertEqual(self.net_sleeps(), [])
        self.assertEqual(net.count("HEAD"), 0)
        recs = self.dataset_records()
        self.assertEqual([(r["status"], r["error_kind"]) for r in recs], [("error", "other")] * 4)
        self.assertIn("404", recs[0]["error"])

    def test_d_partial_network_and_404_does_not_wait(self):
        """(d) 一部が通信の失敗（meigara）で一部が 404（zandaka）・残り 2 種は取れた → 落ちた種に通信以外の失敗が
        混ざる＝待たない・確かめもしない（取れた種があるので今までどおり終了 0）。"""
        net = FakeNet(get_ok_after=0, dns_fail={"meigara"}, http404={"zandaka"})
        rc = self.run_main(net, "--net-wait-seconds", "0.01")
        self.assertEqual(rc, 0)
        self.assertEqual(self.net_events(), [])
        self.assertEqual(self.net_sleeps(), [])
        self.assertEqual(net.count("HEAD"), 0)
        self.assertEqual(len(self.dataset_records()), 4)  # 取り直しは無い
        self.assertEqual(
            {d: (r["status"], r.get("error_kind")) for d, r in self.last_by_dataset().items()},
            {"meigara": ("error", "network"), "seigenichiran": ("saved", None), "shina": ("saved", None), "zandaka": ("error", "other")},
        )
        self.assertNotIn("[net]", self.stdout)

    def test_d_mixed_network_and_404_does_not_wait(self):
        """(d) 通信の失敗と 404 が混ざった回も「全部が通信の失敗」ではない＝待たない。"""
        net = FakeNet(get_ok_after=None, http404={"zandaka"})
        rc = self.run_main(net, "--net-wait-seconds", "0.01")
        self.assertEqual(rc, 1)
        self.assertEqual(self.net_events(), [])
        self.assertEqual(net.count("HEAD"), 0)
        kinds = {r["dataset"]: r["error_kind"] for r in self.dataset_records()}
        self.assertEqual(kinds, {"meigara": "network", "seigenichiran": "network", "shina": "network", "zandaka": "other"})

    # ---- そのほかの道 ----

    def test_retry_fails_again_then_keeps_waiting(self):
        """確かめが通っても取り直しがまた全部通信の失敗なら、残りの回数で待ちを続け、次で通る（点検は最後の行を見る）。"""
        net = FakeNet(head_ok=[True, True], get_ok_after=2)
        rc = self.run_main(net, "--net-wait-seconds", "0.01")
        self.assertEqual(rc, 0)
        self.assertEqual(self.net_events(), ["net_wait", "net_recovered", "net_wait", "net_recovered"])
        rows = [(r["dataset"], r["status"], r.get("round")) for r in self.dataset_records()]
        self.assertEqual([x for x in rows if x[2] == 1], [(d, "error", 1) for d in ALL])
        self.assertEqual([x for x in rows if x[2] == 2], [(d, "saved", 2) for d in ALL])
        res = kpi_clock_sla.check_archive_log(NEXT_MORNING)
        self.assertTrue(res.ok, res.detail)

    def test_env_shortens_wait(self):
        """待ちの秒と回数は環境変数でも変えられる（試験用の口）。"""
        os.environ["JSF_NET_WAIT_SECONDS"] = "0.5"
        os.environ["JSF_NET_WAIT_MAX"] = "2"
        rc = self.run_main(FakeNet(), "--datasets", "zandaka")
        self.assertEqual(rc, 1)
        self.assertEqual(self.net_sleeps(), [0.5, 0.5])
        self.assertEqual(self.net_events(), ["net_wait", "net_probe_fail", "net_wait", "net_probe_fail", "net_giveup"])

    def test_normal_night_does_not_wait(self):
        """通信が正常な晩（4 種とも取れた）→ 待たない・確かめもしない・記録は 4 行だけ（round も error_kind も無い）。"""
        net = FakeNet(get_ok_after=0)
        rc = self.run_main(net, "--net-wait-seconds", "0.01")
        self.assertEqual(rc, 0)
        self.assertEqual(self.net_events(), [])
        self.assertEqual(self.sleeps, [])
        self.assertEqual((net.count("HEAD"), net.count("GET")), (0, 4))
        recs = self.dataset_records()
        self.assertEqual([(r["dataset"], r["status"]) for r in recs], [(d, "saved") for d in ALL])
        self.assertTrue(all("round" not in r and "error_kind" not in r for r in recs))
        self.assertNotIn("[net]", self.stdout)

    def test_partial_failure_max_zero_does_not_wait(self):
        """--net-wait-max 0 は一部だけの通信の失敗でも待たない（今までの動き・取れた種があるので終了 0）。"""
        net = FakeNet(get_ok_after=0, dns_fail={"meigara"})
        rc = self.run_main(net, "--net-wait-max", "0")
        self.assertEqual(rc, 0)
        self.assertEqual(self.net_events(), [])
        self.assertEqual(self.net_sleeps(), [])
        self.assertEqual(net.count("HEAD"), 0)
        self.assertEqual(len(self.dataset_records()), 4)

    def test_max_zero_is_old_behavior(self):
        """--net-wait-max 0 は待たない（今までの動き）。"""
        rc = self.run_main(FakeNet(), "--net-wait-max", "0")
        self.assertEqual(rc, 1)
        self.assertEqual(self.net_events(), [])
        self.assertEqual(self.net_sleeps(), [])

    def test_probe_mode_writes_nothing(self):
        """--probe は 1 件だけ HEAD で確かめ、記録もデータも書かない（通れば 0・通信の失敗なら 1）。"""
        ok_net, ng_net = FakeNet(head_ok=[True]), FakeNet(head_ok=[False])
        self.assertEqual(self.run_main(ok_net, "--probe"), 0)
        self.assertEqual(self.run_main(ng_net, "--probe"), 1)
        self.assertEqual(ok_net.calls + ng_net.calls, [("HEAD", "meigara"), ("HEAD", "meigara")])
        self.assertFalse(self.log_path.exists())
        self.assertFalse(jda.DATA_ROOT.exists())

    def test_probe_http_error_counts_as_reachable(self):
        """確かめに取り先が HTTP で答えたら（405 など）通信は戻った扱い（中身は取り直しの側で確かめる）。"""
        err = urllib.error.HTTPError("https://www.taisyaku.jp/data/meigara.csv", 405, "Method Not Allowed", None, None)
        with mock.patch.object(jda.urllib.request, "urlopen", side_effect=err):
            self.assertEqual(jda.probe_network("https://www.taisyaku.jp/data/meigara.csv"), (True, "HTTP 405"))


class IsNetworkErrorTest(unittest.TestCase):
    def test_network_kinds(self):
        cases = {
            "名前の引き当て（11-30 の実物の形）": urllib.error.URLError(DNS_ERROR),
            "つながらない（断られた）": urllib.error.URLError(ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused")),
            "つながらない（経路なし）": urllib.error.URLError(OSError(errno.ENETUNREACH, "Network is unreachable")),
            "時間切れ（接続）": urllib.error.URLError(socket.timeout("timed out")),
            "時間切れ（読み込み）": socket.timeout("timed out"),
            "途中で切れた": ConnectionResetError(errno.ECONNRESET, "Connection reset by peer"),
        }
        for name, exc in cases.items():
            with self.subTest(name):
                self.assertTrue(jda.is_network_error(exc))

    def test_not_network_kinds(self):
        cases = {
            "404": urllib.error.HTTPError("https://x/y.csv", 404, "Not Found", None, None),
            "503（取り先は答えている）": urllib.error.HTTPError("https://x/y.csv", 503, "Service Unavailable", None, None),
            "URL の形の誤り": urllib.error.URLError("unknown url type: htps"),
            "保存側の OSError": OSError(errno.ENOENT, "No such file or directory"),
            "値の誤り": ValueError("bad"),
        }
        for name, exc in cases.items():
            with self.subTest(name):
                self.assertFalse(jda.is_network_error(exc))

    def test_fetch_with_retry_chain(self):
        """fetch_with_retry が 4 回試行の後に投げる RuntimeError も、原因の鎖をたどって通信の失敗と見分ける。"""
        with mock.patch.object(jda.urllib.request, "urlopen", side_effect=urllib.error.URLError(DNS_ERROR)), \
                mock.patch.object(jda.time, "sleep") as slept:
            with self.assertRaises(RuntimeError) as cm:
                jda.fetch_with_retry("https://www.taisyaku.jp/data/zandaka.csv")
        self.assertEqual(slept.call_count, jda.MAX_RETRIES)  # 取り込みの中の 4 回試行は今のまま
        self.assertIn("Errno 8", str(cm.exception))
        self.assertTrue(jda.is_network_error(cm.exception))


if __name__ == "__main__":
    unittest.main()
