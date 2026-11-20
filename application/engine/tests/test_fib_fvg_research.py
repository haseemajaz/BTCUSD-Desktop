import unittest
import numpy as np
import pandas as pd

from fib_fvg_research import backtest_fvg_timeframe,build_fib_fvg_research


def research_frame():
    count=120
    index=pd.date_range("2026-01-01",periods=count,freq="1h",tz="UTC")
    data=pd.DataFrame({
        "Open":np.full(count,105.0),"High":np.full(count,107.0),
        "Low":np.full(count,103.0),"Close":np.full(count,105.0),
        "Volume":np.full(count,1000.0),
    },index=index)
    # Bullish FVG formed at index 30; later midpoint touch, then a bar hits
    # both stop and target so the conservative policy must record a loss.
    data.iloc[28]=[98,100,96,99,1100]
    data.iloc[29]=[101,111,100,110,2200]
    data.iloc[30]=[112,114,110,113,1800]
    data.iloc[34]=[105,125,90,106,2400]
    return data


class ResearchTests(unittest.TestCase):
    def test_point_in_time_model_uses_stop_first_on_ambiguous_bar(self):
        df=research_frame()
        report=backtest_fvg_timeframe(df,"H1",horizon=20,min_samples=1)
        target=next(row for row in report["trades"] if row["formed"]==str(df.index[30]))
        self.assertEqual(target["outcome"],"LOSS")
        self.assertEqual(target["r"],-1.0)

    def test_multi_timeframe_report_discloses_method_and_sample_gate(self):
        daily=research_frame()
        daily.index=pd.date_range("2026-01-01",periods=len(daily),freq="1d",tz="UTC")
        report=build_fib_fvg_research({"H1":research_frame(),"D1":daily},
                                      horizon=20,min_samples=30)
        self.assertTrue(report["point_in_time"])
        self.assertEqual(report["ambiguous_bar_policy"],"STOP_FIRST")
        self.assertIn(report["timeframes"]["H1"]["status"],
                      {"INSUFFICIENT_SAMPLE","RESEARCH_READY"})


if __name__=="__main__":
    unittest.main()