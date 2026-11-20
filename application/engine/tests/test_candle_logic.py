import unittest
import pandas as pd

from candle_logic import evaluate_candle_logics


class CandleLogicTests(unittest.TestCase):
    def test_every_logic_is_recorded_and_engulfing_matches(self):
        df = pd.DataFrame({
            "Open": [101.0, 100.8, 99.8],
            "High": [101.4, 101.0, 101.5],
            "Low": [100.5, 99.5, 99.6],
            "Close": [100.8, 99.8, 101.2],
            "Volume": [100, 120, 180],
        }, index=pd.date_range("2025-01-01", periods=3, freq="15min", tz="UTC"))
        results = evaluate_candle_logics(df)
        names = {x.name for x in results}
        self.assertEqual(len(results), 40)
        self.assertEqual(len(names), len(results))
        bullish = next(x for x in results if x.name == "Bullish Engulfing")
        self.assertTrue(bullish.matched)
        self.assertTrue(all(isinstance(x.matched, bool) for x in results))
        for expected in (
            "Bullish Harami", "Bearish Harami Cross", "Three Inside Up",
            "Three Outside Down", "Rising Three Methods", "Bullish Kicking",
        ):
            self.assertIn(expected, names)


if __name__ == "__main__":
    unittest.main()