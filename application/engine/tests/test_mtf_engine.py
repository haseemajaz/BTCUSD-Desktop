import unittest
import pandas as pd

from mtf_engine import closed_history


class MTFAlignmentTests(unittest.TestCase):
    def test_h1_bar_is_hidden_until_its_close(self):
        idx = pd.date_range("2025-01-01 10:00", periods=3, freq="1h", tz="UTC")
        df = pd.DataFrame({
            "Open": [100, 101, 102],
            "High": [102, 103, 104],
            "Low": [99, 100, 101],
            "Close": [101, 102, 103],
        }, index=idx)
        at_1045 = closed_history(df, "H1", pd.Timestamp("2025-01-01 10:45", tz="UTC"))
        at_1100 = closed_history(df, "H1", pd.Timestamp("2025-01-01 11:00", tz="UTC"))
        self.assertEqual(len(at_1045), 0)
        self.assertEqual(list(at_1100.index), [idx[0]])


if __name__ == "__main__":
    unittest.main()