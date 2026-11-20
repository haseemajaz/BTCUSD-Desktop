import tempfile
import unittest
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pandas as pd

from bitcoin_native import BitcoinContext
from market_intelligence import build_intelligence,save_intelligence
from options_context import OptionsContext


def frame(direction=1):
    n=120; idx=pd.date_range("2026-09-28",periods=n,freq="15min",tz="UTC")
    close=90000+direction*np.arange(n)*90
    return pd.DataFrame({"Open":close-direction*10,"High":close+150,"Low":close-150,"Close":close,"Volume":np.linspace(1000,1800,n)},index=idx)

def pub(change=4,funding=0.0008,online=True):
    status="ONLINE" if online else "OFFLINE"
    feeds={
      "coinbase":{"status":status,"data":{"kind":"spot","price":100000,"book_imbalance":0.20,"change_24h_pct":change}},
      "kraken":{"status":status,"data":{"kind":"spot","price":100020,"book_imbalance":0.10,"change_24h_pct":change}},
      "binance":{"status":status,"data":{"kind":"spot+perp","price":100010,"mark":100030,"index":100000,"funding_rate_8h":funding,"taker_buy_sell_ratio":1.2,"change_24h_pct":change}},
    }
    return {"feeds":feeds,"reference_price":100010,"broker_deviation_bps":2,"median_funding_rate_8h":funding,"median_perp_basis_bps":3}

class IntelligenceTests(unittest.TestCase):
    def test_bullish_multi_layer_packet_has_explanations(self):
        p=SimpleNamespace(signal="BUY",confidence=85,ptype=SimpleNamespace(value="CHART"))
        ctx=BitcoinContext(datetime.now(timezone.utc),funding_rate_8h=0.0001,oi_change_pct_24h=4,perp_basis_bps=2)
        x=build_intelligence(tick={"bid":100000},df_map={"M15":frame(1),"H1":frame(1)},filtered={"M15":[p]},public_snapshot=pub(funding=0.0001),btc_context=ctx)
        self.assertEqual(x.bias,"BULLISH")
        self.assertTrue(x.reasons)
        self.assertGreater(x.technical_score,0)

    def test_leveraged_fomo_is_high_risk(self):
        ctx=BitcoinContext(datetime.now(timezone.utc),funding_rate_8h=0.0008,oi_change_pct_24h=6,perp_basis_bps=30)
        x=build_intelligence(tick={},df_map={"M15":frame(1)},filtered={},public_snapshot=pub(),btc_context=ctx)
        self.assertEqual(x.psychology,"LEVERAGED_FOMO")
        self.assertEqual(x.risk_state,"HIGH")

    def test_no_public_feeds_still_returns_mt5_analysis(self):
        snap={"feeds":{"x":{"status":"OFFLINE","data":{}}},"reference_price":None}
        x=build_intelligence(tick={},df_map={"H1":frame(-1)},filtered={},public_snapshot=snap,btc_context=None)
        self.assertEqual(x.public_sources,"0/1 online")
        self.assertLess(x.technical_score,0)
        self.assertTrue(any("MT5" in w for w in x.warnings))

    def test_atomic_report_save(self):
        x=build_intelligence(tick={},df_map={"H1":frame(1)},filtered={},public_snapshot={"feeds":{}},btc_context=None)
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"intel.json"; save_intelligence(x,path)
            self.assertIn('"bias"',path.read_text())

    def test_options_layer_detects_downside_hedging_and_event_risk(self):
        options=OptionsContext(
            datetime.now(timezone.utc), atm_iv_30d_pct=85, iv_rank_1y_pct=92,
            put_call_oi_ratio=1.5, skew_25d_pct=8,
            front_expiry_oi_pct=45, max_pain=95000, source="test",
        )
        x=build_intelligence(
            tick={"bid":100000}, df_map={"H1":frame(1)}, filtered={},
            public_snapshot=pub(funding=0.0001), options_context=options,
        )
        self.assertEqual(x.options_regime,"DOWNSIDE_HEDGING")
        self.assertLess(x.options_score,0)
        self.assertEqual(x.risk_state,"ELEVATED")
        self.assertTrue(any("front expiry" in warning for warning in x.warnings))

    def test_packet_contains_scenarios_quality_and_advisory_risk(self):
        x=build_intelligence(
            tick={}, df_map={"H1":frame(-1)}, filtered={},
            public_snapshot={"feeds":{}}, btc_context=None,
        )
        self.assertEqual(len(x.scenarios),3)
        self.assertIn("options_context",x.missing_inputs)
        self.assertIn("technical",x.layer_quality)
        self.assertLessEqual(x.advisory_risk_multiplier,0.5)
        self.assertIn(x.decision_state,{"WAIT","RISK_OFF","SELECTIVE_SHORT"})

if __name__=="__main__":unittest.main()
