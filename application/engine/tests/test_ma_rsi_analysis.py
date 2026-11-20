import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from ma_rsi_analysis import (
    _rsi, analyze_timeframe, build_ma_rsi_analysis, save_ma_rsi,
)


def trend_frame(direction=1):
    count=260
    index=pd.date_range("2026-01-01",periods=count,freq="1h",tz="UTC")
    x=np.arange(count)
    close=90000+direction*x*55+np.sin(x/6)*320
    open_=close-direction*25
    return pd.DataFrame({
        "Open":open_,"High":np.maximum(open_,close)+120,
        "Low":np.minimum(open_,close)-120,"Close":close,
        "Volume":1200+x*2,
    },index=index)


class MARSITests(unittest.TestCase):
    def test_rsi_is_bounded(self):
        values=_rsi(trend_frame()["Close"],14)
        self.assertTrue(((values>=0)&(values<=100)).all())

    def test_flat_market_is_neutral_not_oversold_or_bearish(self):
        df=trend_frame()
        df[["Open","High","Low","Close"]]=100.0
        row=analyze_timeframe(df,"M15")
        self.assertEqual(row["rsi"]["rsi_14"],50.0)
        self.assertEqual(row["macd"]["state"],"NEUTRAL")
        self.assertEqual(row["dmi_adx"]["direction"],"NEUTRAL")
        self.assertEqual(row["volume_weighted_averages"]["hma_state"],"NEUTRAL")
        self.assertEqual(row["bias"],"NEUTRAL")

    def test_session_vwap_is_intraday_only(self):
        intraday=analyze_timeframe(trend_frame(),"H1")
        daily=analyze_timeframe(trend_frame(),"D1")
        self.assertTrue(intraday["volume_weighted_averages"]["session_vwap_applicable"])
        self.assertFalse(daily["volume_weighted_averages"]["session_vwap_applicable"])
        self.assertIsNone(daily["volume_weighted_averages"]["session_vwap_event"])

    def test_bullish_trend_has_ma_and_rsi_packet(self):
        row=analyze_timeframe(trend_frame(1),"H1")
        self.assertIn(row["moving_averages"]["state"],{
            "BULLISH_STACK","BEARISH_STACK","COMPRESSED","MIXED"
        })
        self.assertIn("ema_200",row["moving_averages"]["values"])
        self.assertIn("ema_8_21",row["moving_averages"]["crosses"])
        self.assertIn("rsi_14",row["rsi"])
        self.assertIn(row["rsi"]["regime"],{"BULL_RANGE","BEAR_RANGE","RANGE"})
        self.assertIn("divergences",row["rsi"])
        self.assertIn("stochastic_rsi",row["rsi"])
        self.assertIn("macd",row)
        self.assertIn("dmi_adx",row)
        self.assertIn("volatility_bands",row)
        self.assertIn("volume_weighted_averages",row)
        self.assertIn("session_vwap",row["volume_weighted_averages"])
        self.assertIn("indicator_votes",row)

    def test_packet_summary_and_atomic_save(self):
        packet=build_ma_rsi_analysis({
            "M15":trend_frame(1),"H1":trend_frame(-1),"D1":trend_frame(1)
        })
        self.assertEqual(packet.summary["timeframes_analyzed"],3)
        self.assertIn(packet.mtf_momentum["bias"],{"BULLISH","BEARISH","MIXED"})
        for key in ("bullish_stacks","bearish_stacks","compressed_ribbons",
                    "active_divergences","ma_rsi_conflicts","macd_bullish",
                    "adx_trending","bb_kc_squeezes","vwap_reclaims"):
            self.assertIn(key,packet.summary)
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"ma_rsi.json"
            save_ma_rsi(packet,path)
            self.assertIn('"mtf_momentum"',path.read_text())


if __name__=="__main__":
    unittest.main()