"""Native-boundary doubles: these tests do not import the real MT5 package."""
import io,threading,unittest
from contextlib import redirect_stdout
from types import SimpleNamespace as NS
from unittest.mock import Mock
from test_mt5_feed_safety import FakeMT5,load_feed

class FeedOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.fake=FakeMT5();self.module=load_feed(self.fake);self.cls=self.module.MT5Feed
        self.output=redirect_stdout(io.StringIO());self.output.__enter__();self.addCleanup(self.output.__exit__,None,None,None)
    def feed(self,symbol='BTCUSD',cls=None):return (cls or self.cls)(symbol,retries=1)
    def test_shutdown_failure_releases_local_lease_before_retry(self):
        a=self.feed();a.connect();self.fake.shutdown=Mock(side_effect=OSError('native cleanup'))
        with self.assertRaises(OSError):a.disconnect()
        self.assertFalse(a._connected);self.assertFalse(a._symbol_ok);self.assertEqual(self.cls._connection_users,0)
    def test_failed_shutdown_cannot_decrement_new_peer_on_retry(self):
        a=self.feed();a.connect();self.fake.shutdown=Mock(side_effect=OSError('native cleanup'))
        with self.assertRaises(OSError):a.disconnect()
        b=self.feed();b.connect();self.fake.shutdown.reset_mock();self.fake.shutdown.side_effect=None
        a.disconnect();self.assertEqual(self.cls._connection_users,1);self.fake.shutdown.assert_not_called();b.disconnect()
    def test_subclass_release_does_not_shutdown_base_peer(self):
        class Child(self.cls):pass
        a=self.feed();b=self.feed(cls=Child);a.connect();b.connect();b.disconnect()
        self.assertEqual(self.fake.shutdown_calls,0);self.assertEqual(self.cls._connection_users,1);a.disconnect()
    def test_secondary_healthy_connection_does_not_reinitialize_native_ipc(self):
        a=self.feed();a.connect();b=self.feed();b.connect();self.assertEqual(self.fake.initialize_calls,1);b.disconnect();a.disconnect()
    def test_account_read_failure_after_initialize_releases_session(self):
        a=self.feed();self.fake.account_info=Mock(side_effect=ValueError('account'))
        with self.assertRaisesRegex(ValueError,'account'):a.connect()
        self.assertFalse(a._connected);self.assertEqual(self.cls._connection_users,0);self.assertEqual(self.fake.shutdown_calls,1)
    def test_symbol_resolution_failure_rolls_back_new_lease(self):
        a=self.feed();self.fake.symbol_select=Mock(side_effect=OSError('selection'))
        with self.assertRaisesRegex(OSError,'selection'):a.connect()
        self.assertFalse(a._connected);self.assertEqual(self.cls._connection_users,0);self.assertEqual(self.fake.shutdown_calls,1)
    def test_failed_join_does_not_leave_extra_owner(self):
        a=self.feed();a.connect();b=self.feed();self.fake.account_info=Mock(side_effect=ValueError('account'))
        with self.assertRaises(ValueError):b.connect()
        self.assertEqual(self.cls._connection_users,1);self.assertFalse(b._connected);self.assertEqual(self.fake.shutdown_calls,0);a.disconnect()
    def test_explicit_unrelated_symbol_never_falls_back_to_bitcoin(self):
        a=self.feed('ETHUSD');self.fake.symbol_info_tick=lambda sym:None if sym=='ETHUSD' else self.fake.tick
        self.assertIsNone(a._resolve_symbol())
    def test_explicit_broker_contract_never_changes_to_another_alias(self):
        a=self.feed('BTCUSDm');self.fake.symbol_info_tick=lambda sym:None if sym=='BTCUSDm' else self.fake.tick
        self.assertIsNone(a._resolve_symbol())
    def test_failed_selection_is_not_accepted_from_cached_tick(self):
        a=self.feed();self.fake.symbol_select=Mock(return_value=False);self.assertIsNone(a._resolve_symbol())
    def test_successful_initialize_without_terminal_metadata_is_not_connected(self):
        a=self.feed();self.fake.terminal_info=lambda:None
        with self.assertRaises(RuntimeError):a.connect()
        self.assertFalse(a._connected);self.assertEqual(self.cls._connection_users,0);self.assertEqual(self.fake.shutdown_calls,1)
    def test_original_connect_failure_survives_cleanup_failure(self):
        a=self.feed();self.fake.symbol_select=Mock(side_effect=ValueError('selection'));self.fake.shutdown=Mock(side_effect=OSError('cleanup'))
        with self.assertRaisesRegex(ValueError,'selection') as caught:a.connect()
        self.assertFalse(a._connected);self.assertEqual(self.cls._connection_users,0);self.assertTrue(any('cleanup' in n for n in getattr(caught.exception,'__notes__',[])))
    def test_base_release_does_not_shutdown_subclass_peer(self):
        class Child(self.cls):pass
        a=self.feed();b=self.feed(cls=Child);a.connect();b.connect();a.disconnect()
        self.assertEqual(self.fake.shutdown_calls,0);self.assertEqual(self.cls._connection_users,1);b.disconnect();self.assertEqual(self.fake.shutdown_calls,1)
    def test_disconnect_waits_for_owned_native_tick_read(self):
        a=self.feed();a.connect();entered=threading.Event();release=threading.Event();closed=threading.Event();errors=[]
        def tick(sym):entered.set();release.wait(2);return self.fake.tick
        def read():
            try:a.get_tick()
            except BaseException as e:errors.append(e)
        def close():
            try:a.disconnect()
            except BaseException as e:errors.append(e)
            finally:closed.set()
        self.fake.symbol_info_tick=tick;reader=threading.Thread(target=read);closer=threading.Thread(target=close)
        reader.start();self.assertTrue(entered.wait(1));closer.start()
        try:self.assertFalse(closed.wait(.1),'Native session closed during an in-flight owned read')
        finally:release.set();reader.join(2);closer.join(2)
        self.assertFalse(errors);self.assertFalse(reader.is_alive());self.assertFalse(closer.is_alive());self.assertEqual(self.fake.shutdown_calls,1)
    def test_default_btcusd_discovers_broker_alias(self):
        a=self.feed();self.fake.symbol_info_tick=lambda sym:self.fake.tick if sym=='BTCUSDm' else None
        self.assertTrue(a.connect());self.assertEqual(a.symbol,'BTCUSDm');self.assertEqual(a.requested_symbol,'BTCUSD');a.disconnect()
    def test_valid_explicit_symbol_is_preserved(self):
        a=self.feed('ETHUSD');selected=[];self.fake.symbol_select=lambda sym,on:selected.append(sym) or True
        self.assertTrue(a.connect());self.assertEqual(a.symbol,'ETHUSD');self.assertEqual(selected,['ETHUSD']);a.disconnect()
    def test_missing_explicit_symbol_remains_unavailable_without_identity_change(self):
        a=self.feed('BTCUSDm');self.fake.symbol_info_tick=lambda sym:None
        self.assertTrue(a.connect());self.assertFalse(a._symbol_ok);self.assertEqual(a.get_tick(),{});self.assertEqual(a.symbol,'BTCUSDm');a.disconnect()
    def test_generic_alias_recovery_stays_in_bitcoin_alias_set(self):
        a=self.feed();self.fake.symbol_info_tick=lambda sym:self.fake.tick if sym=='BTCUSDm' else None;a.connect();a._symbol_ok=False
        self.fake.symbol_info_tick=lambda sym:self.fake.tick if sym=='BTCUSD.' else None
        self.assertTrue(a.ensure_symbol());self.assertEqual(a.symbol,'BTCUSD.');self.assertEqual(a.requested_symbol,'BTCUSD');a.disconnect()
    def test_duplicate_connect_and_disconnect_do_not_double_count(self):
        a=self.feed();self.assertTrue(a.connect());self.assertTrue(a.connect());self.assertEqual(self.cls._connection_users,1);a.disconnect();a.disconnect();self.assertEqual(self.fake.shutdown_calls,1)
    def test_transport_loss_reinitializes_without_extra_lease(self):
        a=self.feed();a.connect();self.fake.terminal_up=False;self.assertTrue(a.ensure_connected());self.assertEqual(self.fake.initialize_calls,2);self.assertEqual(self.cls._connection_users,1);a.disconnect()
    def test_symbol_failure_during_reconnect_retains_only_existing_lease(self):
        a=self.feed();a.connect();self.fake.terminal_up=False;self.fake.symbol_select=Mock(side_effect=ValueError('selection'))
        with self.assertRaises(ValueError):a.ensure_connected()
        self.assertEqual(self.cls._connection_users,1);self.assertFalse(a._symbol_ok);a.disconnect();self.assertEqual(self.cls._connection_users,0)
    def test_initialize_exception_attempts_unowned_cleanup(self):
        a=self.feed();self.fake.initialize=Mock(side_effect=OSError('initialize'))
        with self.assertRaisesRegex(OSError,'initialize'):a.connect()
        self.assertFalse(a._connected);self.assertEqual(self.fake.shutdown_calls,1)
    def test_fatal_resolution_failure_preserves_original_and_releases(self):
        a=self.feed();self.fake.symbol_select=Mock(side_effect=KeyboardInterrupt())
        with self.assertRaises(KeyboardInterrupt):a.connect()
        self.assertFalse(a._connected);self.assertEqual(self.cls._connection_users,0);self.assertEqual(self.fake.shutdown_calls,1)
    def test_join_failure_does_not_shutdown_peer_even_if_selection_fails(self):
        a=self.feed();a.connect();b=self.feed();self.fake.symbol_select=Mock(side_effect=ValueError('selection'))
        with self.assertRaises(ValueError):b.connect()
        self.assertFalse(b._connected);self.assertEqual(self.cls._connection_users,1);self.assertEqual(self.fake.shutdown_calls,0);a.disconnect()
    def test_unformattable_cleanup_error_does_not_mask_primary(self):
        class Bad(Exception):
            def __str__(self):raise RuntimeError('format')
        a=self.feed();self.fake.symbol_select=Mock(side_effect=ValueError('primary'));self.fake.shutdown=Mock(side_effect=Bad())
        with self.assertRaisesRegex(ValueError,'primary') as caught:a.connect()
        self.assertTrue(any('unavailable cleanup error message' in n for n in caught.exception.__notes__));self.assertFalse(a._connected)
    def test_successful_retry_after_connect_rollback_has_single_lease(self):
        a=self.feed();select=self.fake.symbol_select;self.fake.symbol_select=Mock(side_effect=ValueError('select'))
        with self.assertRaises(ValueError):a.connect()
        self.fake.symbol_select=select;self.assertTrue(a.connect());self.assertEqual(self.cls._connection_users,1);a.disconnect();self.assertEqual(self.fake.shutdown_calls,2)
    def test_invalid_tick_clears_symbol_readiness_without_releasing_peer(self):
        a=self.feed();b=self.feed();a.connect();b.connect();self.fake.tick=NS(bid=102,ask=100,time=1700000000)
        self.assertEqual(a.get_tick(),{});self.assertFalse(a._symbol_ok);self.assertEqual(self.cls._connection_users,2);a.disconnect();self.assertEqual(self.fake.shutdown_calls,0);b.disconnect()
    def test_subclasses_ignore_shadowed_registry_attributes(self):
        class Child(self.cls):_connection_users=999;_connection_lock=object()
        a=self.feed();b=self.feed(cls=Child);a.connect();b.connect();self.assertEqual(self.cls._connection_users,2);b.disconnect();a.disconnect();self.assertEqual(self.fake.shutdown_calls,1)
    def test_four_concurrent_owners_shutdown_only_after_all_release(self):
        feeds=[self.feed() for _ in range(4)];barrier=threading.Barrier(4);errors=[]
        def run(a):
            try:a.connect();barrier.wait(2);a.disconnect()
            except BaseException as e:errors.append(e)
        workers=[threading.Thread(target=run,args=(a,)) for a in feeds]
        for t in workers:t.start()
        for t in workers:t.join(3)
        self.assertTrue(all(not t.is_alive() for t in workers));self.assertFalse(errors);self.assertEqual(self.cls._connection_users,0);self.assertEqual(self.fake.initialize_calls,1);self.assertEqual(self.fake.shutdown_calls,1)
    def test_whitespace_symbol_is_normalized_once(self):
        a=self.feed(' BTCUSDm ');self.assertEqual(a.requested_symbol,'BTCUSDm');self.assertTrue(a.connect());self.assertEqual(a.symbol,'BTCUSDm');a.disconnect()
    def test_false_native_initialization_never_acquires_lease(self):
        a=self.feed();self.fake.initialize=Mock(return_value=False);self.assertFalse(a.connect());self.assertFalse(a._connected);self.assertEqual(self.cls._connection_users,0);a.disconnect();self.assertEqual(self.fake.shutdown_calls,0)
    def test_disconnect_failure_does_not_allow_second_shutdown(self):
        a=self.feed();a.connect();self.fake.shutdown=Mock(side_effect=SystemExit('cleanup'))
        with self.assertRaises(SystemExit):a.disconnect()
        a.disconnect();self.fake.shutdown.assert_called_once();self.assertFalse(a._connected)
    def test_account_history_and_spec_reads_are_serialized_with_disconnect(self):
        for public,native,args in [('get_account','account_info',()),('get_ohlcv','copy_rates_from_pos',('M1',2)),('get_symbol_spec','symbol_info',())]:
            with self.subTest(method=public):
                self.fake=FakeMT5();self.module.mt5=self.fake;self.cls._connection_users=0;a=self.feed();a.connect()
                entered=threading.Event();release=threading.Event();closed=threading.Event();errors=[];original=getattr(self.fake,native)
                def blocked(*arg):entered.set();release.wait(2);return original(*arg)
                setattr(self.fake,native,blocked)
                def read():
                    try:getattr(a,public)(*args)
                    except BaseException as e:errors.append(e)
                def close():
                    try:a.disconnect()
                    except BaseException as e:errors.append(e)
                    finally:closed.set()
                reader=threading.Thread(target=read);closer=threading.Thread(target=close);reader.start();self.assertTrue(entered.wait(1));closer.start()
                try:self.assertFalse(closed.wait(.1))
                finally:release.set();reader.join(2);closer.join(2)
                self.assertFalse(errors);self.assertFalse(reader.is_alive());self.assertFalse(closer.is_alive());self.assertEqual(self.fake.shutdown_calls,1)
    def test_nonboolean_selection_acknowledgements_do_not_resolve(self):
        a=self.feed()
        for value in [1,'true',None,False]:
            with self.subTest(value=value):self.fake.symbol_select=Mock(return_value=value);self.assertIsNone(a._resolve_symbol())
