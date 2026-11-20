import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


class FakeMT5(types.SimpleNamespace):
    def __init__(self):
        super().__init__()
        for index, name in enumerate((
            'TIMEFRAME_M1', 'TIMEFRAME_M5', 'TIMEFRAME_M15', 'TIMEFRAME_M30',
            'TIMEFRAME_H1', 'TIMEFRAME_H4', 'TIMEFRAME_D1', 'TIMEFRAME_W1'
        ), 1):
            setattr(self, name, index)
        self.initialize_calls = 0
        self.shutdown_calls = 0
        self.terminal_up = True
        self.tick = types.SimpleNamespace(bid=100.0, ask=101.0, time=1_700_000_000)
        self.rates = [
            {'time': 1_700_000_000, 'open': 100, 'high': 102, 'low': 99,
             'close': 101, 'tick_volume': 10},
            {'time': 1_700_000_060, 'open': 101, 'high': 103, 'low': 100,
             'close': 102, 'tick_volume': 12},
        ]

    def initialize(self):
        self.initialize_calls += 1
        self.terminal_up = True
        return True

    def shutdown(self):
        self.shutdown_calls += 1
        self.terminal_up = False

    def last_error(self):
        return (0, 'ok')

    def terminal_info(self):
        return types.SimpleNamespace(company='test', build=1, connected=True) if self.terminal_up else None

    def account_info(self):
        return None

    def symbol_select(self, symbol, enabled):
        return True

    def symbol_info_tick(self, symbol):
        return self.tick

    def symbol_info(self, symbol):
        return types.SimpleNamespace(digits=2)

    def copy_rates_from_pos(self, symbol, timeframe, start_pos, bars):
        return self.rates[:bars]


def load_feed(fake):
    name = 'mt5_feed_safety_under_test'
    spec = importlib.util.spec_from_file_location(name, Path('mt5_feed.py'))
    module = importlib.util.module_from_spec(spec)
    missing = object()
    previous = sys.modules.get('MetaTrader5', missing)
    sys.modules['MetaTrader5'] = fake
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        if previous is missing:
            sys.modules.pop('MetaTrader5', None)
        else:
            sys.modules['MetaTrader5'] = previous
    module.time.sleep = lambda seconds: None
    module.MT5Feed._connection_users = 0
    return module


class MT5FeedSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_feed(FakeMT5())

    def setUp(self):
        self.fake = FakeMT5()
        self.module.mt5 = self.fake
        self.module.MT5Feed._connection_users = 0

    def test_shared_connection_is_not_shutdown_by_secondary_feed(self):
        primary = self.module.MT5Feed('BTCUSD', retries=1)
        secondary = self.module.MT5Feed('BTCUSD', retries=1)
        self.assertTrue(primary.connect())
        self.assertTrue(secondary.connect())
        self.assertEqual(self.module.MT5Feed._connection_users, 2)
        secondary.disconnect()
        self.assertEqual(self.fake.shutdown_calls, 0)
        self.assertTrue(primary.ensure_connected())
        primary.disconnect()
        self.assertEqual(self.fake.shutdown_calls, 1)

    def test_invalid_ticks_fail_closed(self):
        feed = self.module.MT5Feed(retries=1)
        self.assertTrue(feed.connect())
        self.fake.tick = types.SimpleNamespace(bid=101, ask=100, time=1_700_000_000)
        self.assertEqual(feed.get_tick(), {})
        self.fake.tick = types.SimpleNamespace(bid=float('nan'), ask=101, time=1_700_000_000)
        self.assertEqual(feed.get_tick(), {})
        feed.disconnect()

    def test_ohlcv_validation_rejects_bad_geometry_and_parameters(self):
        feed = self.module.MT5Feed(retries=1)
        self.assertTrue(feed.connect())
        valid = feed.get_ohlcv('M1', bars=2)
        self.assertEqual(len(valid), 2)
        self.fake.rates[0]['high'] = 90
        self.assertIsNone(feed.get_ohlcv('M1', bars=2))
        self.assertIsNone(feed.get_ohlcv('UNKNOWN', bars=2))
        self.assertIsNone(feed.get_ohlcv('M1', bars=0))
        self.assertIsNone(feed.get_ohlcv('M1', bars=True))
        feed.disconnect()

    def test_constructor_rejects_invalid_symbol_and_retries(self):
        with self.assertRaises(ValueError):
            self.module.MT5Feed('', 1)
        with self.assertRaises(ValueError):
            self.module.MT5Feed('BTCUSD', 0)
        with self.assertRaises(ValueError):
            self.module.MT5Feed('BTCUSD', True)


if __name__ == '__main__':
    unittest.main()
