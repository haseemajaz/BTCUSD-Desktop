"""Synthetic recovery/history regressions; never opens a native terminal."""
import unittest, tempfile, copy, threading, sqlite3
from pathlib import Path
from datetime import datetime, timezone
from types import SimpleNamespace as NS
from unittest.mock import patch, Mock
from contextlib import contextmanager, closing
from test_desktop_v3992 import PaperTests as _PaperFixture
from paper_book import PaperBook

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        import server
        self.s=server
        p=patch.object(server,'state',copy.deepcopy(server.state));p.start();self.addCleanup(p.stop)
        self.event=threading.Event()
    def test_broker_outage_preserves_native_lease(self):
        feed=NS(transport_status=lambda:False,disconnect=Mock(),connect=Mock())
        with patch.object(self.s,'_wait_for_stop',return_value=False):
            self.s._web_feed_failure(feed,'Broker offline',4,self.event)
        feed.disconnect.assert_not_called();feed.connect.assert_not_called()
    def test_outage_retry_count_is_not_reset(self):
        feed=NS(transport_status=lambda:False,disconnect=Mock(),connect=Mock())
        with patch.object(self.s,'_wait_for_stop',return_value=False):
            n=self.s._web_feed_failure(feed,'Broker offline',9,self.event)
        self.assertEqual(n,10)
    def test_startup_exception_retries_and_recovers(self):
        feed=NS(connect=Mock(side_effect=[OSError('IPC busy'),True]))
        with patch.object(self.s,'_wait_for_stop',return_value=False):
            self.assertTrue(self.s._connect_web_feed(feed,self.event))
        self.assertEqual(feed.connect.call_count,2)
    def test_startup_false_retries_and_recovers(self):
        feed=NS(connect=Mock(side_effect=[False,False,True]))
        with patch.object(self.s,'_wait_for_stop',return_value=False):
            self.assertTrue(self.s._connect_web_feed(feed,self.event))
        self.assertEqual(feed.connect.call_count,3)
    def test_startup_stop_cancels_retry(self):
        feed=NS(connect=Mock(side_effect=OSError('IPC busy')))
        def stop(*args):self.event.set();return True
        with patch.object(self.s,'_wait_for_stop',side_effect=stop):
            self.assertFalse(self.s._connect_web_feed(feed,self.event))
        self.assertEqual(feed.connect.call_count,1)
    def test_pre_stopped_startup_never_connects(self):
        self.event.set();feed=NS(connect=Mock())
        self.assertFalse(self.s._connect_web_feed(feed,self.event));feed.connect.assert_not_called()
    def test_retry_marks_transport_unknown_and_blocks_publication(self):
        self.s.state.update(connected=True,transport_connected=True,publication_state='READY')
        feed=NS(connect=Mock(side_effect=[RuntimeError('terminal absent'),True]))
        def inspect(*args):
            self.assertIsNone(self.s.state['transport_connected'])
            self.assertEqual(self.s.state['publication_state'],'BLOCKED');return False
        with patch.object(self.s,'_wait_for_stop',side_effect=inspect):self.s._connect_web_feed(feed,self.event)
    def test_retry_delay_is_bounded(self):
        feed=NS(connect=Mock(side_effect=[False]*7+[True]))
        with patch.object(self.s,'_wait_for_stop',return_value=False) as wait:
            self.s._connect_web_feed(feed,self.event)
        self.assertEqual([c.args[0] for c in wait.call_args_list],[5,10,20,30,30,30,30])
    def test_stale_quote_with_connected_transport_can_reset(self):
        feed=NS(transport_status=lambda:True,disconnect=Mock(),connect=Mock())
        with patch.object(self.s,'_wait_for_stop',return_value=False):self.s._web_feed_failure(feed,'stale',4,self.event)
        feed.disconnect.assert_called_once();feed.connect.assert_called_once()
    def test_stopped_outage_does_not_reset(self):
        self.event.set();feed=NS(transport_status=lambda:False,disconnect=Mock(),connect=Mock())
        self.s._web_feed_failure(feed,'offline',4,self.event);feed.disconnect.assert_not_called()

class HistorySnapshotTests(unittest.TestCase):
    setUp=_PaperFixture.setUp
    signal=_PaperFixture.signal
    prepare=_PaperFixture.prepare
    process=_PaperFixture.process
    def test_history_reads_use_one_sqlite_snapshot(self):
        self.prepare();self.process();statements=[];original=self.book.db
        @contextmanager
        def traced():
            with original() as db:
                db.set_trace_callback(statements.append);yield db
        with patch.object(self.book,'db',traced):data=self.book.history()
        self.assertEqual(data['total'],len(data['trades']))
        first_select=next(i for i,s in enumerate(statements) if s.startswith('SELECT'))
        self.assertTrue(any(s.startswith('BEGIN') for s in statements[:first_select]))
    def test_wal_writer_cannot_mix_history_generations(self):
        self.prepare();self.process()
        with self.book.db() as db:db.execute('PRAGMA journal_mode=WAL')
        original=self.book.db;triggered=[]
        @contextmanager
        def traced():
            with original() as db:
                def trace(sql):
                    if sql.startswith('SELECT status,COUNT') and not triggered:
                        triggered.append(True)
                        with closing(sqlite3.connect(self.book.path)) as writer, writer:
                            writer.execute("UPDATE paper_trades SET status='WIN',pnl_r=(tp-entry)/(entry-sl),exit_price=tp,current_price=tp,closed_utc=last_quote_utc,reason='synthetic concurrent writer'")
                db.set_trace_callback(trace);yield db
        with patch.object(self.book,'db',traced):data=self.book.history()
        self.assertEqual(data['trades'][0]['status'],'OPEN');self.assertEqual(data['counts'],{'OPEN':1});self.assertEqual(data['pnl_r'],0)
        self.assertEqual(self.book.history()['counts'],{'WIN':1})

class CacheDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        import server
        self.s=server;self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        for name,val in [('DATA_DIR',Path(self.tmp.name)),('workspace_cache',None),('workspace_last_saved',0.),('state',copy.deepcopy(server.state))]:
            p=patch.object(server,name,val);p.start();self.addCleanup(p.stop)
        self.client=server.app.test_client()
    def test_corrupt_saved_cache_reports_storage_error(self):
        (self.s.DATA_DIR/'last-good-workspace.json').write_text('{broken')
        data=self.client.get('/api/workspace').json
        self.assertTrue(data['storage']['display_cache_error']);self.assertTrue(data['display_only'])
    def test_missing_cache_is_not_storage_failure(self):
        data=self.client.get('/api/workspace').json
        self.assertEqual(data['storage']['display_cache_error'],'')
    def test_failed_write_error_visible_in_workspace_api(self):
        self.s.state.setdefault('diag',{})['display_cache_error']='OSError: disk full'
        data=self.client.get('/api/workspace').json
        self.assertIn('disk full',data['storage']['display_cache_error'])
    def test_successful_cache_write_clears_old_error(self):
        self.s.state.setdefault('diag',{})['display_cache_error']='OSError: disk full'
        # A successful cache write now requires a structurally valid completed
        # display and a still-current final publication, not the empty startup state.
        snapshot=copy.deepcopy(self.s.state)
        snapshot.update(symbol='BTCUSD',price=100.,quote_time_utc=datetime.now(timezone.utc).isoformat())
        with patch.object(self.s,'_capture_publication',return_value=(snapshot,{'ready':True})),patch.object(self.s,'_finish_publication',return_value={'ready':True}),patch.object(self.s,'terminal_cache',dict(symbol='BTCUSD',timeframes={})):
            self.s._remember_workspace()
        self.assertTrue((self.s.DATA_DIR/'last-good-workspace.json').exists())
        self.assertEqual(self.s.workspace_cache['price'],100.)
        self.assertNotIn('display_cache_error',self.s.state['diag'])
    def test_wrong_cache_shape_is_reported(self):
        (self.s.DATA_DIR/'last-good-workspace.json').write_text('[]')
        data=self.client.get('/api/workspace').json
        self.assertTrue(data['storage']['display_cache_error'])

del _PaperFixture

class StartupIntegrationTests(unittest.TestCase):
    def test_native_exception_does_not_kill_scanner_startup(self):
        import server
        event=threading.Event();feed=NS(disconnect=Mock())
        attempts=[]
        def connect():
            attempts.append(True)
            if len(attempts)==1:raise OSError('synthetic IPC busy')
            event.set();return True
        feed.connect=Mock(side_effect=connect)
        with patch.object(server,'MT5_AVAILABLE',True),patch.object(server,'MT5Feed',return_value=feed,create=True),patch.object(server,'state',copy.deepcopy(server.state)),patch.object(server,'_wait_for_stop',return_value=False):
            server.scanner_loop(event)
        self.assertEqual(len(attempts),2);feed.disconnect.assert_called_once()

class SelectedTradeTests(unittest.TestCase):
    setUp=HistorySnapshotTests.setUp
    signal=HistorySnapshotTests.signal
    prepare=HistorySnapshotTests.prepare
    process=HistorySnapshotTests.process
    def test_selected_trade_refreshed_outside_current_page(self):
        self.prepare();self.process();data=self.book.history(offset=100,selected_id=1)
        self.assertEqual(data['trades'],[]);self.assertEqual(data['selected_trade']['id'],1)
    def test_unknown_selected_trade_returns_none(self):
        self.prepare();self.assertIsNone(self.book.history(selected_id=999)['selected_trade'])
    def test_invalid_selected_trade_id_is_rejected(self):
        self.prepare()
        for value in (True,0,-1,1.,'1',2**63):
            with self.subTest(value=value),self.assertRaises(ValueError):self.book.history(selected_id=value)

class HistoryAPIValidationTests(unittest.TestCase):
    setUp=CacheDiagnosticsTests.setUp
    def test_invalid_selected_id_returns_400(self):
        for value in ('0','-1','01','1.0','abc','9223372036854775808','1&selected_id=2'):
            with self.subTest(value=value):self.assertEqual(self.client.get('/api/paper/history?selected_id='+value).status_code,400)
    def test_valid_missing_selected_id_returns_no_record(self):
        response=self.client.get('/api/paper/history?selected_id=1')
        self.assertEqual(response.status_code,200);self.assertIsNone(response.json['selected_trade'])

class PaperSourceIdentityTests(unittest.TestCase):
    setUp=HistorySnapshotTests.setUp
    signal=HistorySnapshotTests.signal
    prepare=HistorySnapshotTests.prepare
    process=HistorySnapshotTests.process
    from test_desktop_v3992 import PaperTests as _Fixture
    advance=_Fixture.advance
    trades=_Fixture.trades
    del _Fixture
    def test_changed_server_cannot_make_win(self):
        self.prepare();self.process();self.advance(bid=130.,ask=130.1);self.snap['account']['server']='Other'
        self.process();self.assertEqual(self.trades()[0]['status'],'INCONCLUSIVE');self.assertIsNone(self.trades()[0]['pnl_r'])
    def test_changed_login_cannot_make_loss(self):
        self.prepare();self.process();self.advance(bid=80.,ask=80.1);self.snap['account']['login']=124
        self.process();self.assertEqual(self.trades()[0]['status'],'INCONCLUSIVE')
    def test_changed_currency_breaks_source_continuity(self):
        self.prepare();self.process();self.advance();self.snap['account']['currency']='EUR';self.process()
        self.assertEqual(self.trades()[0]['status'],'INCONCLUSIVE')
    def test_same_source_survives_database_reopen(self):
        self.prepare();self.process();self.book=PaperBook(self.book.path);self.advance(bid=125.1,ask=125.2);self.process()
        self.assertEqual(self.trades()[0]['status'],'WIN')
    def test_missing_account_cannot_close_or_open(self):
        self.prepare();self.process();self.advance(bid=130.,ask=130.1);self.snap['account']={}
        self.assertFalse(self.process());self.assertEqual(self.trades()[0]['status'],'OPEN')
    def test_malformed_account_cannot_open(self):
        for acct in (None,{},dict(login=True,server='x',currency='USD'),dict(login=1,server='',currency='USD')):
            with self.subTest(acct=acct):
                self.prepare();self.snap['account']=acct;self.assertFalse(self.process());self.assertEqual(self.trades(),[])
    def test_source_switch_same_timestamp_is_not_discarded(self):
        self.prepare();self.process();self.snap['account']['server']='Other';self.snap['bid']=130.;self.snap['ask']=130.1
        self.process();self.assertEqual(self.trades()[0]['status'],'INCONCLUSIVE')
    def test_legacy_open_row_unknown_source_is_inconclusive(self):
        self.prepare();self.process()
        with self.book.db() as db:
            db.execute('ALTER TABLE paper_trades DROP COLUMN context_key');db.execute('ALTER TABLE paper_quotes DROP COLUMN context_key')
        self.book=PaperBook(self.book.path);self.advance(bid=130.,ask=130.1);self.process()
        self.assertEqual(self.trades()[0]['status'],'INCONCLUSIVE');self.assertEqual(len(self.book.history()['events']),2)
    def test_legacy_completed_record_is_preserved(self):
        self.prepare();self.process();self.advance(bid=130.,ask=130.1);self.process()
        with self.book.db() as db:
            db.execute('ALTER TABLE paper_trades DROP COLUMN context_key');db.execute('ALTER TABLE paper_quotes DROP COLUMN context_key')
        self.book=PaperBook(self.book.path)
        self.assertEqual(self.trades()[0]['status'],'WIN');self.assertGreater(self.trades()[0]['pnl_r'],0)
    def test_migration_is_idempotent(self):
        self.prepare();self.process()
        for _ in range(3):self.book=PaperBook(self.book.path)
        self.assertEqual(len(self.trades()),1)

if __name__=='__main__':unittest.main()
