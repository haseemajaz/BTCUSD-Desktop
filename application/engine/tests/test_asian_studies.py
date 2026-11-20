import unittest
import numpy as np
import pandas as pd

from asian_studies import ASIAN_STUDIES, detect_asian_studies, heikin_ashi


class AsianStudyTests(unittest.TestCase):
    def frame(self):
        rng = np.random.default_rng(3)
        n = 240
        close = 2000 + np.cumsum(rng.normal(0.2, 1.0, n))
        open_ = np.r_[close[0], close[:-1]]
        return pd.DataFrame({
            "Open": open_,
            "High": np.maximum(open_, close)+rng.uniform(0.1, 1.2, n),
            "Low": np.minimum(open_, close)-rng.uniform(0.1, 1.2, n),
            "Close": close,
            "Volume": rng.integers(100, 1000, n),
        }, index=pd.date_range("2025-01-01", periods=n, freq="1h", tz="UTC"))

    def test_four_candidate_studies_are_registered(self):
        self.assertEqual(set(ASIAN_STUDIES), {
            "heikin_ashi", "ichimoku", "three_line_break",
            "chanlun_simplified",
        })

    def test_heikin_ashi_has_same_rows_without_future_shift(self):
        df = self.frame()
        ha = heikin_ashi(df)
        self.assertEqual(list(ha.index), list(df.index))
        self.assertEqual(len(ha), len(df))

    def test_all_candidate_detectors_smoke_and_geometry(self):
        results = detect_asian_studies(self.frame(), "H1")
        self.assertIsInstance(results, list)
        for item in results:
            if item.signal == "BUY":
                self.assertLess(item.stop_loss, item.entry)
                self.assertGreater(item.take_profit, item.entry)
            elif item.signal == "SELL":
                self.assertGreater(item.stop_loss, item.entry)
                self.assertLess(item.take_profit, item.entry)


if __name__ == "__main__":
    unittest.main()