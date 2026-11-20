"""Cooperating MT5 transport-generation and history-reselection regressions.
All native operations use doubles; no Windows/broker validation is implied.
"""
import io
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace as NS
from unittest.mock import Mock
from test_mt5_feed_safety import FakeMT5, load_feed


class GenerationTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeMT5()
        self.module = load_feed(self.fake)
        self.cls = self.module.MT5Feed
        self.out = redirect_stdout(io.StringIO())
        self.out.__enter__()
        self.addCleanup(self.out.__exit__, None, None, None)
        self.feeds = []
        self.addCleanup(self.close)

    def close(self):
        for feed in self.feeds:
            feed.disconnect()

    def feed(self, symbol='BTCUSDm', cls=None):
        feed = (cls or self.cls)(symbol, retries=1)
        self.feeds.append(feed)
        self.assertTrue(feed.connect())
        return feed

    def lost_and_recovered(self):
        peer = self.feed()
        owner = self.feed()
        self.fake.terminal_up = False
        self.assertTrue(owner.ensure_connected())
        self.fake.symbol_select = Mock(return_value=False)
        return peer, owner

    def test_peer_tick_requires_selection_after_transport_reinitialize(self):
        peer, _ = self.lost_and_recovered()
        self.assertEqual(peer.get_tick(), {})
        self.fake.symbol_select.assert_called_once_with('BTCUSDm', True)

    def test_peer_history_not_read_when_reselection_fails(self):
        peer, _ = self.lost_and_recovered()
        self.fake.copy_rates_from_pos = Mock(return_value=self.fake.rates)
        self.assertIsNone(peer.get_ohlcv('M1', 2))
        self.fake.copy_rates_from_pos.assert_not_called()

    def test_peer_specs_not_read_under_prior_generation_permission(self):
        peer, _ = self.lost_and_recovered()
        self.fake.symbol_info = Mock(return_value=NS(digits=2, trade_tick_size=.01,
            trade_tick_value=1., trade_tick_value_loss=1., volume_min=.01,
            volume_max=10., volume_step=.01))
        self.assertEqual(peer.get_symbol_spec(), {})
        self.fake.symbol_info.assert_not_called()

    def test_peer_ensure_symbol_revalidates_generation(self):
        peer, _ = self.lost_and_recovered()
        self.assertFalse(peer.ensure_symbol())
        self.assertFalse(peer._symbol_ok)

    def test_explicit_peer_does_not_fall_back_after_transport_change(self):
        peer, _ = self.lost_and_recovered()
        self.fake.symbol_select = Mock(side_effect=lambda symbol, _: symbol != 'BTCUSDm')
        self.assertEqual(peer.get_tick(), {})
        self.assertEqual(peer.symbol, 'BTCUSDm')
        self.assertEqual(self.fake.symbol_select.call_args_list[0].args, ('BTCUSDm', True))
        self.assertEqual(self.fake.symbol_select.call_count, 1)

    def test_generic_peer_can_recover_to_new_bitcoin_alias(self):
        peer = self.feed('BTCUSD')
        owner = self.feed()
        self.fake.terminal_up = False
        owner.ensure_connected()
        self.fake.symbol_select = Mock(side_effect=lambda symbol, _: symbol == 'BTCUSD.')
        self.assertTrue(peer.get_tick())
        self.assertEqual(peer.symbol, 'BTCUSD.')
        self.assertEqual(peer.requested_symbol, 'BTCUSD')

    def test_failed_reinitialize_invalidates_peer_cache_even_if_native_recovers(self):
        peer = self.feed()
        owner = self.feed()
        self.fake.terminal_up = False
        def fail():
            self.fake.terminal_up = True
            raise OSError('native reinit failure')
        self.fake.initialize = fail
        with self.assertRaisesRegex(OSError, 'native reinit failure'):
            owner.ensure_connected()
        self.fake.symbol_select = Mock(return_value=False)
        self.assertEqual(peer.get_tick(), {})
        self.assertEqual(self.cls._connection_users, 2)

    def test_false_reinitialize_invalidates_peer_cache(self):
        peer = self.feed()
        owner = self.feed()
        self.fake.terminal_up = False
        def fail():
            self.fake.terminal_up = True
            return False
        self.fake.initialize = fail
        self.assertFalse(owner.ensure_connected())
        self.fake.symbol_select = Mock(return_value=False)
        self.assertEqual(peer.get_tick(), {})

    def test_subclass_cannot_shadow_shared_generation(self):
        class Child(self.cls):
            _connection_generation = -99
        peer = self.feed(cls=Child)
        owner = self.feed()
        self.fake.terminal_up = False
        owner.ensure_connected()
        self.fake.symbol_select = Mock(return_value=False)
        self.assertEqual(peer.get_tick(), {})

    def test_healthy_join_does_not_invalidate_prior_selection(self):
        peer = self.feed()
        self.feed()
        self.fake.symbol_select = Mock(return_value=False)
        self.assertTrue(peer.get_tick())
        self.fake.symbol_select.assert_not_called()
        self.assertEqual(self.fake.initialize_calls, 1)

    def test_successful_revalidation_is_cached_within_generation(self):
        peer, _ = self.lost_and_recovered()
        self.fake.symbol_select = Mock(return_value=True)
        self.assertTrue(peer.get_tick())
        self.assertTrue(peer.get_tick())
        self.fake.symbol_select.assert_called_once_with('BTCUSDm', True)

    def test_reinitialize_preserves_leases_and_last_owner_shutdown(self):
        peer, owner = self.lost_and_recovered()
        self.assertEqual(self.cls._connection_users, 2)
        owner.disconnect()
        self.assertEqual(self.fake.shutdown_calls, 0)
        peer.disconnect()
        self.assertEqual(self.fake.shutdown_calls, 1)
        self.assertEqual(self.cls._connection_users, 0)

    def test_history_failed_reselection_cannot_read_cached_rates(self):
        peer = self.feed()
        self.fake.copy_rates_from_pos = Mock(side_effect=[None, self.fake.rates])
        self.fake.symbol_select = Mock(return_value=False)
        self.assertIsNone(peer.get_ohlcv('M1', 2))
        self.assertEqual(self.fake.copy_rates_from_pos.call_count, 1)
        self.assertFalse(peer._symbol_ok)

    def test_history_reselection_requires_boolean_ack(self):
        peer = self.feed()
        for ack in [1, 'true', None]:
            with self.subTest(ack=ack):
                # Re-establish a genuine current-generation selection.
                self.fake.symbol_select = Mock(return_value=True)
                self.assertTrue(peer.ensure_symbol())
                self.fake.copy_rates_from_pos = Mock(side_effect=[[], self.fake.rates])
                self.fake.symbol_select = Mock(return_value=ack)
                self.assertIsNone(peer.get_ohlcv('M1', 2))
                self.assertEqual(self.fake.copy_rates_from_pos.call_count, 1)
                self.assertFalse(peer._symbol_ok)

    def test_history_selection_exception_invalidates_readiness(self):
        peer = self.feed()
        self.fake.copy_rates_from_pos = Mock(return_value=None)
        self.fake.symbol_select = Mock(side_effect=OSError('selection unavailable'))
        with self.assertRaisesRegex(OSError, 'selection unavailable'):
            peer.get_ohlcv('M1', 2)
        self.assertFalse(peer._symbol_ok)
        self.assertEqual(self.fake.copy_rates_from_pos.call_count, 1)

    def test_history_reselection_interruption_invalidates_readiness(self):
        peer = self.feed()
        self.fake.copy_rates_from_pos = Mock(return_value=None)
        self.fake.symbol_select = Mock(side_effect=KeyboardInterrupt())
        with self.assertRaises(KeyboardInterrupt):
            peer.get_ohlcv('M1', 2)
        self.assertFalse(peer._symbol_ok)

    def test_history_valid_reselection_retains_single_retry(self):
        peer = self.feed()
        self.fake.copy_rates_from_pos = Mock(side_effect=[None, self.fake.rates])
        self.fake.symbol_select = Mock(return_value=True)
        frame = peer.get_ohlcv('M1', 2)
        self.assertEqual(len(frame), 2)
        self.assertEqual(self.fake.copy_rates_from_pos.call_count, 2)
        self.fake.symbol_select.assert_called_once_with('BTCUSDm', True)
        self.assertTrue(peer._symbol_ok)

    def test_history_second_empty_response_remains_unavailable(self):
        peer = self.feed()
        self.fake.copy_rates_from_pos = Mock(return_value=[])
        self.assertIsNone(peer.get_ohlcv('M1', 2))
        self.assertEqual(self.fake.copy_rates_from_pos.call_count, 2)

    def test_history_rejection_does_not_close_peer_transport(self):
        peer = self.feed()
        self.feed()
        self.fake.copy_rates_from_pos = Mock(return_value=[])
        self.fake.symbol_select = Mock(return_value=False)
        self.assertIsNone(peer.get_ohlcv('M1', 2))
        self.assertEqual(self.fake.shutdown_calls, 0)
        self.assertEqual(self.cls._connection_users, 2)

    def test_history_valid_direct_read_does_not_reselect(self):
        peer = self.feed()
        self.fake.symbol_select = Mock(return_value=False)
        self.assertEqual(len(peer.get_ohlcv('M1', 2)), 2)
        self.fake.symbol_select.assert_not_called()
