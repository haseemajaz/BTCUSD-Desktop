"""Synthetic regression tests for the pandas-compatible OHLCV transformation."""
import contextlib
import io
import unittest
import warnings
from unittest.mock import Mock
import pandas as pd
from test_mt5_feed_safety import FakeMT5, load_feed

class FeedPandasCompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeMT5()
        self.module = load_feed(self.fake)
        self.output = contextlib.redirect_stdout(io.StringIO())
        self.output.__enter__()
        self.addCleanup(self.output.__exit__, None, None, None)
        self.feed = self.module.MT5Feed('BTCUSD', 1)
        self.assertTrue(self.feed.connect())
        self.addCleanup(self.feed.disconnect)

    def test_closed_candle_values_columns_and_utc_index(self):
        self.fake.copy_rates_from_pos = Mock(return_value=self.fake.rates)
        actual = self.feed.get_ohlcv('M1', 2)
        self.fake.copy_rates_from_pos.assert_called_once_with('BTCUSD', self.fake.TIMEFRAME_M1, 1, 2)
        expected = pd.DataFrame({'Open':[100,101], 'High':[102,103], 'Low':[99,100], 'Close':[101,102], 'Volume':[10,12]},
            index=pd.DatetimeIndex(pd.to_datetime([1700000000,1700000060],unit='s',utc=True), name='time'))
        pd.testing.assert_frame_equal(actual, expected)

    def test_open_candle_request_stays_explicit(self):
        self.fake.copy_rates_from_pos = Mock(return_value=self.fake.rates)
        self.assertIsNotNone(self.feed.get_ohlcv('M1', 2, closed_only=False))
        self.fake.copy_rates_from_pos.assert_called_once_with('BTCUSD', self.fake.TIMEFRAME_M1, 0, 2)

    def test_invalid_rows_still_fail_closed(self):
        for field, bad in [('high',90), ('close',float('nan')), ('tick_volume',-1), ('open',0)]:
            with self.subTest(field=field):
                self.fake.rates = FakeMT5().rates
                self.fake.rates[0][field] = bad
                self.assertIsNone(self.feed.get_ohlcv('M1', 2))
        self.fake.rates = FakeMT5().rates
        self.fake.rates[1]['time'] = self.fake.rates[0]['time']
        self.assertIsNone(self.feed.get_ohlcv('M1', 2))

    def test_successful_feed_has_no_inplace_deprecation(self):
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter('always')
            self.assertIsNotNone(self.feed.get_ohlcv('M1', 2))
        self.assertFalse([w for w in captured if 'inplace keyword' in str(w.message)])

if __name__ == '__main__':
    unittest.main()
