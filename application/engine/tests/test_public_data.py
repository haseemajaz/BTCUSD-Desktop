import tempfile
import time
import unittest
import math
from datetime import datetime, timezone
from pathlib import Path

from bitcoin_native import BitcoinContext
from public_data import (
    PublicDataHub, Provider, FeedState, merge_context, _book_imbalance,
)


class PublicDataTests(unittest.TestCase):
    def test_failures_are_isolated_and_never_raised_to_caller(self):
        def broken(timeout):
            raise OSError("provider unavailable")
        with tempfile.TemporaryDirectory() as td:
            hub=PublicDataHub(True,0.1,Path(td)/"cache.json",Path(td)/"hist.jsonl",
                              providers=[Provider("broken",broken,60)])
            snap=hub.refresh_once(); hub.stop()
            self.assertEqual(snap["online"],0)
            self.assertEqual(snap["feeds"]["broken"]["status"],"OFFLINE")
            self.assertIn("provider unavailable",snap["feeds"]["broken"]["error"])

    def test_one_failed_source_does_not_hide_healthy_source(self):
        def good(timeout): return {"kind":"spot","price":100000.0}
        def bad(timeout): raise TimeoutError("slow")
        with tempfile.TemporaryDirectory() as td:
            hub=PublicDataHub(True,0.1,Path(td)/"cache.json",Path(td)/"hist.jsonl",
                providers=[Provider("good",good,60),Provider("bad",bad,60)])
            hub.refresh_once(); snap=hub.snapshot(100100); hub.stop()
            self.assertEqual(snap["online"],1)
            self.assertEqual(snap["reference_price"],100000.0)
            self.assertAlmostEqual(snap["broker_deviation_bps"],10.0)

    def test_reference_uses_median_not_single_outlier(self):
        providers=[]
        with tempfile.TemporaryDirectory() as td:
            hub=PublicDataHub(True,1,Path(td)/"c",Path(td)/"h",providers=[Provider("a",lambda t:{"kind":"spot","price":99900},60),Provider("b",lambda t:{"kind":"spot","price":100000},60),Provider("c",lambda t:{"kind":"spot","price":130000},60)])
            now=datetime.now(timezone.utc)
            for name,price in [("a",99900),("b",100000),("c",130000)]:
                hub.states[name]=FeedState(name,"ONLINE",now,now,now,data={"kind":"spot","price":price})
            self.assertEqual(hub.snapshot()["reference_price"],100000)

    def test_manual_context_wins_and_public_fills_missing_fields(self):
        now=datetime.now(timezone.utc)
        manual=BitcoinContext(now,etf_net_flow_usd_1d=250_000_000,source="manual")
        public=BitcoinContext(now,funding_rate_8h=0.0001,open_interest_usd=1e9,source="public")
        merged=merge_context(manual,public)
        self.assertEqual(merged.etf_net_flow_usd_1d,250_000_000)
        self.assertEqual(merged.funding_rate_8h,0.0001)
        self.assertIn("manual",merged.source)

    def test_disabled_hub_returns_valid_nonblocking_snapshot(self):
        with tempfile.TemporaryDirectory() as td:
            hub=PublicDataHub(False,1,Path(td)/"c",Path(td)/"h",providers=[])
            hub.start()
            snap=hub.snapshot(100000)
            self.assertEqual(snap["mode"],"DISABLED")
            self.assertEqual(snap["online"],0)

    def test_provider_configuration_and_empty_provider_list_are_respected(self):
        with self.assertRaises(ValueError):
            Provider("", lambda timeout: {}, 30)
        with self.assertRaises(ValueError):
            Provider("bad", lambda timeout: {}, math.nan)
        with tempfile.TemporaryDirectory() as td:
            hub = PublicDataHub(
                True, 1, Path(td)/"c", Path(td)/"h", providers=[]
            )
            self.assertEqual(hub.snapshot()["total"], 0)

    def test_invalid_public_prices_and_crossed_quotes_stay_offline(self):
        providers = [
            Provider("negative", lambda timeout: {"price": -1}, 60),
            Provider(
                "crossed",
                lambda timeout: {"price": 100, "bid": 101, "ask": 100},
                60,
            ),
        ]
        with tempfile.TemporaryDirectory() as td:
            hub = PublicDataHub(
                True, 1, Path(td)/"c", Path(td)/"h", providers=providers
            )
            snapshot = hub.refresh_once()
            self.assertEqual(snapshot["online"], 0)
            self.assertEqual(snapshot["feeds"]["negative"]["status"], "OFFLINE")
            self.assertEqual(snapshot["feeds"]["crossed"]["status"], "OFFLINE")

    def test_order_book_ignores_non_finite_and_non_positive_levels(self):
        value = _book_imbalance(
            [["100", "2"], ["nan", "5"], ["99", "-1"]],
            [["101", "1"], ["inf", "1"], ["0", "5"]],
        )
        self.assertGreater(value, 0)
        with self.assertRaises(ValueError):
            _book_imbalance([], [], limit=0)

    def test_naive_cached_timestamp_cannot_break_snapshot(self):
        with tempfile.TemporaryDirectory() as td:
            cache = Path(td) / "cache.json"
            cache.write_text(
                '{"feeds":{"one":{"last_success_utc":"2026-01-01T00:00:00",'
                '"data":{"kind":"spot","price":100}}}}',
                encoding="utf-8",
            )
            hub = PublicDataHub(
                True, 1, cache, Path(td)/"h",
                providers=[Provider("one", lambda timeout: {"price": 100}, 60)],
            )
            self.assertEqual(hub.snapshot()["online"], 0)

if __name__=="__main__": unittest.main()
