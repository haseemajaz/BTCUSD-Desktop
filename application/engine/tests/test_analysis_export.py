import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pandas as pd

from analysis_export import (
    AI_PROMPT,build_export_snapshot,export_latest_to_desktop,
    render_text,save_export_snapshot,
)


def frame(freq="1h"):
    count=120
    index=pd.date_range("2026-01-01",periods=count,freq=freq,tz="UTC")
    close=90000+np.arange(count)*10
    return pd.DataFrame({
        "Open":close-5,"High":close+30,"Low":close-30,"Close":close,
        "Volume":np.arange(count)+100,
    },index=index)


class ExportTests(unittest.TestCase):
    def test_snapshot_limits_each_timeframe_to_100_closed_candles(self):
        empty=SimpleNamespace(to_dict=lambda: {})
        snapshot=build_export_snapshot(
            symbol="BTCUSD",df_map={
                "H1":frame("1h"),"D1":frame("1d"),"W1":frame("7d"),
            },
            filtered={},intelligence=empty,radar=empty,candle_matrix=empty,
            fib_fvg=empty,
        )
        self.assertEqual(len(snapshot["candles"]["H1"]),100)
        self.assertIsNotNone(snapshot["last_closed_daily_candle"])
        self.assertIn("shape",snapshot["candles"]["W1"][-1])

    def test_text_contains_prompt_levels_and_all_candle_rows(self):
        empty=SimpleNamespace(to_dict=lambda: {"levels":[1,2,3]})
        snapshot=build_export_snapshot(
            symbol="BTCUSD",df_map={"M1":frame("1min"),"D1":frame("1d")},
            filtered={},intelligence=empty,radar=empty,candle_matrix=empty,
            fib_fvg=empty,
        )
        text=render_text(snapshot)
        self.assertIn("AI ANALYSIS PROMPT",text)
        self.assertIn("100 MOST RECENT CLOSED CANDLES",text)
        self.assertIn("LAST CLOSED D1 CANDLE",text)
        self.assertIn("Do not invent",AI_PROMPT)

    def test_export_writes_timestamped_txt_to_selected_desktop(self):
        empty=SimpleNamespace(to_dict=lambda: {})
        snapshot=build_export_snapshot(
            symbol="BTCUSD",df_map={"D1":frame("1d")},filtered={},
            intelligence=empty,radar=empty,candle_matrix=empty,fib_fvg=empty,
        )
        with tempfile.TemporaryDirectory() as td:
            source=Path(td)/"source.json"; desktop=Path(td)/"Desktop"
            save_export_snapshot(snapshot,source)
            path=export_latest_to_desktop(source,desktop)
            self.assertTrue(path.exists())
            self.assertEqual(path.suffix,".txt")
            self.assertIn("COMPLETE AI ANALYSIS EXPORT",path.read_text())


if __name__=="__main__":
    unittest.main()