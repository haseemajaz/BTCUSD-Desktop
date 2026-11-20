import tempfile
import unittest
from pathlib import Path
import pandas as pd

from data_manager import inspect_quality, write_snapshot, load_snapshot


class DataManagerTests(unittest.TestCase):
    def frame(self):
        idx = pd.date_range("2025-01-01", periods=4, freq="15min", tz="UTC")
        return pd.DataFrame({
            "Open": [100, 101, 102, 103],
            "High": [102, 103, 104, 105],
            "Low": [99, 100, 101, 102],
            "Close": [101, 102, 103, 104],
        }, index=idx)

    def test_quality_and_verified_snapshot(self):
        df = self.frame()
        quality = inspect_quality(df, "M15")
        self.assertEqual(quality.missing_intervals, 0)
        with tempfile.TemporaryDirectory() as tmp:
            manifest = write_snapshot(df, "M15", tmp)
            loaded = load_snapshot(tmp, "M15")
            self.assertEqual(len(loaded), len(df))
            self.assertEqual(len(manifest["sha256"]), 64)

    def test_detects_missing_interval(self):
        df = self.frame().drop(self.frame().index[2])
        self.assertEqual(inspect_quality(df, "M15").missing_intervals, 1)


if __name__ == "__main__":
    unittest.main()