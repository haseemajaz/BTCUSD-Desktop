import json
import math
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import numpy as np

from candle_matrix import CandleMatrix, save_candle_matrix
from fib_fvg_analysis import save_fib_fvg
from fib_fvg_research import save_fib_fvg_research
from ma_rsi_analysis import save_ma_rsi
from market_intelligence import save_intelligence
from smc_price_action import save_smc_price_action
from trade_radar import _candidate, save_radar, scan_trade_radar


def frame(freq="1h", periods=80):
    index=pd.date_range("2026-01-01",periods=periods,freq=freq,tz="UTC")
    values=[100+i*0.1 for i in range(periods)]
    return pd.DataFrame({
        "Open":[x-0.05 for x in values],
        "High":[x+0.3 for x in values],
        "Low":[x-0.3 for x in values],
        "Close":values,
        "Volume":[1000.0]*periods,
    },index=index)


def matrix(**overrides):
    values=dict(
        generated_utc="2026-01-01T00:00:00+00:00",
        required_timeframes=["H1"],available_timeframes=["H1"],
        coverage_pct=100,consensus_bias="BULLISH",consensus_score=25,
        alignment_pct=100,conflict=False,
        frames={"H1":{"bias":"BULLISH","score":25}},summary=[],
    )
    values.update(overrides)
    return CandleMatrix(**values)


class V3917RadarPublicationTests(unittest.TestCase):
    def test_radar_rejects_bad_limits_grid_and_matrix_metadata(self):
        with self.assertRaisesRegex(ValueError,"max_candidates"):
            scan_trade_radar({"H1":frame()},matrix(),max_candidates=True)
        with self.assertRaisesRegex(ValueError,"off-grid"):
            scan_trade_radar({"H4":frame("1h")},matrix())
        with self.assertRaisesRegex(ValueError,"metadata"):
            scan_trade_radar(
                {"H1":frame()},matrix(coverage_pct=math.nan)
            )

    def test_invalid_candidate_geometry_is_not_published(self):
        row=_candidate(
            "H1","BROKEN BUY","BUY",80,100,99,98,100,
            {"bias":"BULLISH","score":20},["reason"],[],
        )
        self.assertIsNone(row)

    def test_candidate_specific_blocker_does_not_leak_to_other_side(self):
        periods=200
        index=pd.date_range(
            "2026-01-01",periods=periods,freq="1h",tz="UTC"
        )
        close=np.r_[
            np.linspace(100,130,160),
            130+np.sin(np.arange(40))*0.01,
        ]
        history=pd.DataFrame({
            "Open":close-0.005,"High":close+0.03,
            "Low":close-0.03,"Close":close,"Volume":1000,
        },index=index)
        bearish=matrix(
            consensus_bias="BEARISH",consensus_score=-30,
            frames={"H1":{"bias":"BEARISH","score":-50}},
        )
        packet=scan_trade_radar({"H1":history},bearish)
        squeeze=next(
            row for row in packet.candidates
            if row["setup"]=="VOLATILITY SQUEEZE RADAR"
        )
        self.assertEqual(squeeze["direction"],"SELL")
        self.assertNotIn("H1 candle structure is bearish",squeeze["blockers"])
        row=_candidate(
            "H1","BROKEN SELL","SELL",80,100,101,102,100,
            {"bias":"BEARISH","score":-20},["reason"],[],
        )
        self.assertIsNone(row)

    def test_packet_writers_reject_nonfinite_json(self):
        packet=SimpleNamespace(to_dict=lambda:{"bad":math.nan})
        writers=(
            save_radar,save_smc_price_action,save_ma_rsi,save_fib_fvg,
            save_candle_matrix,save_intelligence,
        )
        with tempfile.TemporaryDirectory() as folder:
            for i,writer in enumerate(writers):
                with self.subTest(writer=writer.__name__):
                    with self.assertRaises(ValueError):
                        writer(packet,Path(folder)/f"{i}.json")
            with self.assertRaises(ValueError):
                save_fib_fvg_research(
                    {"bad":math.inf},Path(folder)/"research.json"
                )

    def test_packet_writer_failure_is_visible(self):
        packet=SimpleNamespace(to_dict=lambda:{"ok":True})
        with tempfile.TemporaryDirectory() as folder:
            with patch(
                "runtime_utils.os.replace",side_effect=OSError("disk full")
            ):
                with self.assertRaisesRegex(OSError,"disk full"):
                    save_radar(packet,Path(folder)/"radar.json")

    def test_concurrent_packet_writes_leave_complete_json(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"radar.json"
            errors=[]
            def write(number):
                try:
                    save_radar(
                        SimpleNamespace(to_dict=lambda:{"number":number}),path
                    )
                except Exception as exc:  # pragma: no cover - assertion below
                    errors.append(exc)
            threads=[threading.Thread(target=write,args=(i,)) for i in range(20)]
            for thread in threads: thread.start()
            for thread in threads: thread.join()
            self.assertEqual(errors,[])
            self.assertIn(json.loads(path.read_text())["number"],range(20))
            self.assertEqual(list(Path(folder).glob("*.tmp")),[])


if __name__=="__main__":
    unittest.main()