import tempfile
import unittest
import math
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import pandas as pd

from bitcoin_native import BitcoinContext, BitcoinContextFeed, detect_bitcoin_native


def frame(trend=0.0):
    n=90
    idx=pd.date_range("2026-09-28T00:00:00Z", periods=n, freq="15min")
    close=100000 + np.arange(n)*trend
    return pd.DataFrame({"Open":close-10,"High":close+100,"Low":close-100,
                         "Close":close,"Volume":np.full(n,1000.0)},index=idx)

class BitcoinNativeTests(unittest.TestCase):
    def test_context_loader_rejects_stale_rows(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"ctx.csv"
            p.write_text("time_utc,funding_rate_8h,oi_change_pct_24h,source\n2026-09-29T00:00:00Z,0.001,8,test\n")
            feed=BitcoinContextFeed(p,max_age_hours=2)
            self.assertIsNone(feed.latest(datetime(2026,9,29,4,tzinfo=timezone.utc)))

    def test_context_loader_rejects_invalid_age_and_negative_notional(self):
        with self.assertRaises(ValueError):
            BitcoinContextFeed("unused.csv", max_age_hours=math.nan)
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"ctx.csv"
            p.write_text(
                "time_utc,open_interest_usd,long_liquidations_usd_1h,"
                "cme_gap_low,cme_gap_high\n"
                "2026-09-29T00:00:00Z,-1,-2,110,100\n",
                encoding="utf-8",
            )
            ctx=BitcoinContextFeed(p,2).latest(
                datetime(2026,9,29,1,tzinfo=timezone.utc)
            )
            self.assertIsNone(ctx.open_interest_usd)
            self.assertIsNone(ctx.long_liquidations_usd_1h)
            self.assertIsNone(ctx.cme_gap_low)
            self.assertIsNone(ctx.cme_gap_high)

    def test_crowded_longs_emit_bearish_reversal(self):
        df=frame(300.0)  # >4% over 20 bars
        ctx=BitcoinContext(datetime.now(timezone.utc),funding_rate_8h=0.0008,
                           oi_change_pct_24h=8.0,perp_basis_bps=45)
        names={p.name:p for p in detect_bitcoin_native(df,"M15",ctx)}
        self.assertIn("BTC Crowded-Long Derivatives Reversal",names)
        self.assertEqual(names["BTC Crowded-Long Derivatives Reversal"].signal,"SELL")

    def test_downside_cascade_emits_exhaustion(self):
        df=frame()
        df.iloc[-1,df.columns.get_loc("Open")]=100000
        df.iloc[-1,df.columns.get_loc("High")]=100100
        df.iloc[-1,df.columns.get_loc("Low")]=97000
        df.iloc[-1,df.columns.get_loc("Close")]=100050
        df.iloc[-1,df.columns.get_loc("Volume")]=12000
        ctx=BitcoinContext(datetime.now(timezone.utc),oi_change_pct_24h=-4,
                           long_liquidations_usd_1h=100_000_000,
                           short_liquidations_usd_1h=10_000_000)
        found=[p for p in detect_bitcoin_native(df,"M15",ctx)
               if p.name=="BTC Long-Liquidation Exhaustion"]
        self.assertTrue(found)
        self.assertEqual(found[0].signal,"BUY")

if __name__ == "__main__": unittest.main()
