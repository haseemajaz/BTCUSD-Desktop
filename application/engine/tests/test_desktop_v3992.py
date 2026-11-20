"""Automatic paper simulation, retained display and honest transport regression.
All quotes, terminals and outcomes are synthetic. No MT5 order is placed.
"""
import unittest,tempfile,copy,time,threading,sqlite3
from pathlib import Path
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace as NS
from unittest.mock import patch,Mock
from test_desktop_v3988 import DemoExecutionTests as _Fixture
from test_mt5_feed_safety import FakeMT5,load_feed
from paper_book import PaperBook
import live_safety

class PaperTests(unittest.TestCase):
    setUp=_Fixture.setUp
    signal=_Fixture.signal
    def prepare(self,side='BUY'):
        self.when=datetime.now(timezone.utc)-timedelta(seconds=2)
        row=self.signal()
        if side=='SELL':row.update(signal='SELL',direction='BEARISH',sl=110.,tp=75.)
        snap=self.s.snapshot
        snap.update(connected=True,publication_state='READY',last_success_monotonic=time.monotonic(),quote_time_utc=self.when.isoformat(),bid=100.,ask=100.1)
        snap['diag']['final_vote']['side']=side
        self.book=PaperBook(self.path/'paper.sqlite3')
        self.snap=snap
        return row
    def process(self):
        when=self.when
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):return when if tz else when.replace(tzinfo=None)
        with patch('live_safety.datetime',Clock):return self.book.process(self.snap,now=self.when)
    def advance(self,seconds=2,bid=100.,ask=100.1):
        self.when+=timedelta(seconds=seconds)
        self.snap.update(quote_time_utc=self.when.isoformat(),bid=bid,ask=ask,last_success_monotonic=time.monotonic())
    def trades(self):return self.book.history()['trades']
    def test_automatic_entry_records_spread_and_no_broker_send(self):
        self.prepare();self.assertTrue(self.process());self.assertEqual(self.trades()[0]['entry'],100.1);self.assertEqual(self.b.sends,[])
    def test_sell_entry_uses_bid(self):
        self.prepare('SELL');self.process();self.assertEqual(self.trades()[0]['entry'],100.)
    def test_duplicate_quote_cannot_duplicate_trade(self):
        self.prepare();self.process();self.process();self.assertEqual(len(self.trades()),1)
    def test_same_event_deduplicates_after_close_and_restart(self):
        self.prepare();self.process();self.advance(bid=125.1,ask=125.2);self.process();self.book=PaperBook(self.book.path);self.advance();self.process();self.assertEqual(len(self.trades()),1)
    def test_buy_target_is_win_with_recorded_return(self):
        self.prepare();self.process();self.advance(bid=125.1,ask=125.2);self.process();t=self.trades()[0];self.assertEqual(t['status'],'WIN');self.assertEqual(t['exit_price'],125.);self.assertGreater(t['pnl_r'],0)
    def test_buy_stop_includes_adverse_sampled_slippage(self):
        self.prepare();self.process();self.advance(bid=89.,ask=89.1);self.process();t=self.trades()[0];self.assertEqual(t['status'],'LOSS');self.assertEqual(t['exit_price'],89.);self.assertLess(t['pnl_r'],-1)
    def test_sell_target_uses_ask(self):
        self.prepare('SELL');self.process();self.advance(bid=74.8,ask=75.);self.process();self.assertEqual(self.trades()[0]['status'],'WIN')
    def test_sell_stop_uses_ask(self):
        self.prepare('SELL');self.process();self.advance(bid=109.95,ask=110.05);self.process();self.assertEqual(self.trades()[0]['status'],'LOSS')
    def test_gap_is_not_invented_win(self):
        self.prepare();self.process();self.advance(40,bid=130.,ask=130.1);self.process();t=self.trades()[0];self.assertEqual(t['status'],'INCONCLUSIVE');self.assertIsNone(t['pnl_r']);self.assertIsNone(t['exit_price'])
    def test_gap_survives_restart(self):
        self.prepare();self.process();self.book=PaperBook(self.book.path);self.advance(60,bid=80.,ask=80.1);self.process();self.assertEqual(self.trades()[0]['status'],'INCONCLUSIVE')
    def test_no_resolution_while_publication_blocked(self):
        self.prepare();self.process();self.advance(bid=130.,ask=130.1);self.snap['publication_state']='BLOCKED';self.assertFalse(self.process());self.assertEqual(self.trades()[0]['status'],'OPEN')
    def test_building_does_not_open_trade(self):
        self.prepare();self.snap['publication_state']='BUILDING';self.assertFalse(self.process());self.assertEqual(self.trades(),[])
    def test_stale_quote_does_not_open_trade(self):
        self.prepare();self.snap['quote_time_utc']=(self.when-timedelta(seconds=6)).isoformat();self.assertFalse(self.process());self.assertEqual(self.trades(),[])
    def test_disconnected_does_not_open_trade(self):
        self.prepare();self.snap['connected']=False;self.assertFalse(self.process())
    def test_conflicting_vote_does_not_open_trade(self):
        self.prepare();self.snap['diag']['final_vote']['conflict']=True;self.process();self.assertEqual(self.trades(),[])
    def test_one_group_does_not_open_trade(self):
        self.prepare();self.snap['diag']['final_vote']['agreeing_groups']=1;self.process();self.assertEqual(self.trades(),[])
    def test_boolean_group_count_is_not_valid(self):
        self.prepare();self.snap['diag']['final_vote']['agreeing_groups']=True;self.process();self.assertEqual(self.trades(),[])
    def test_expired_signal_does_not_open_trade(self):
        row=self.prepare();row['expires_utc']=(self.when-timedelta(seconds=1)).isoformat();self.process();self.assertEqual(self.trades(),[])
    def test_invalid_price_does_not_open_trade(self):
        self.prepare();self.snap['bid']=float('nan');self.assertFalse(self.process());self.assertEqual(self.trades(),[])
    def test_one_active_simulation_per_symbol(self):
        row=self.prepare();self.process();self.advance();row['event_id']='second';self.process();self.assertEqual(len(self.trades()),1)
    def test_out_of_order_quote_is_ignored(self):
        self.prepare();self.process();self.advance(-1,bid=130.,ask=130.1);self.assertFalse(self.process());self.assertEqual(self.trades()[0]['status'],'OPEN')
    def test_history_pagination_does_not_delete_older_records(self):
        row=self.prepare();self.process();self.advance(bid=125.1,ask=125.2);self.process();self.advance();row['event_id']='second';row['expires_utc']=(self.when+timedelta(seconds=10)).isoformat();self.process();page=self.book.history(limit=1,offset=1);self.assertEqual(page['total'],2);self.assertEqual(page['trades'][0]['id'],1)
    def test_event_log_retained_for_entry_and_outcome(self):
        self.prepare();self.process();self.advance(bid=89.,ask=89.1);self.process();self.assertEqual([e['kind'] for e in self.book.history()['events']],['LOSS','OPEN'])
    def test_invalid_history_range_rejected(self):
        self.prepare()
        for limit,offset in [(0,0),(201,0),(True,0),(1,-1)]:
            with self.subTest(limit=limit),self.assertRaises(ValueError):self.book.history(limit=limit,offset=offset)
    def test_storage_failure_does_not_call_broker(self):
        self.prepare()
        with patch.object(self.book,'db',side_effect=OSError('disk full')):
            with self.assertRaises(OSError):self.process()
        self.assertEqual(self.b.sends,[])

class TransportTests(unittest.TestCase):
    def setUp(self):
        self.fake=FakeMT5();self.m=load_feed(self.fake);self.feed=self.m.MT5Feed('BTCUSD',retries=1)
        self.addCleanup(self.feed.disconnect)
    def test_terminal_ipc_metadata_is_not_broker_connection(self):
        self.assertTrue(self.feed.connect());self.fake.terminal_info=lambda:NS(company='test',build=1,connected=False)
        self.assertFalse(self.feed.ensure_connected())
    def test_no_tick_read_while_server_disconnected(self):
        self.feed.connect();self.fake.terminal_info=lambda:NS(company='test',build=1,connected=False)
        self.fake.symbol_info_tick=Mock();self.assertEqual(self.feed.get_tick(),{});self.fake.symbol_info_tick.assert_not_called()
    def test_server_recovery_reuses_lease_without_shutdown(self):
        self.feed.connect();native_init=self.fake.initialize_calls
        self.fake.terminal_info=lambda:NS(company='test',build=1,connected=False);self.assertFalse(self.feed.ensure_connected())
        self.fake.terminal_info=lambda:NS(company='test',build=1,connected=True);self.assertTrue(self.feed.ensure_connected());self.assertEqual(self.fake.initialize_calls,native_init)
    def test_status_probe_does_not_initialize_or_shutdown(self):
        before=(self.fake.initialize_calls,self.fake.shutdown_calls)
        self.assertFalse(self.feed.transport_status());self.assertEqual(before,(self.fake.initialize_calls,self.fake.shutdown_calls))
    def test_missing_connected_flag_does_not_authorize_quote(self):
        self.feed.connect();self.fake.terminal_info=lambda:NS(company='test',build=1);self.assertFalse(self.feed.ensure_connected())
    def test_boolean_like_connected_flag_rejected(self):
        self.feed.connect();self.fake.terminal_info=lambda:NS(company='test',build=1,connected=1);self.assertFalse(self.feed.ensure_connected())

class WorkspaceAPITests(unittest.TestCase):
    def setUp(self):
        import server
        self.s=server;self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.stack=[]
        for name,value in [('DATA_DIR',Path(self.tmp.name)),('workspace_cache',None),('workspace_last_saved',0.),('state',copy.deepcopy(server.state))]:
            p=patch.object(server,name,value);p.start();self.addCleanup(p.stop)
        self.client=server.app.test_client()
    def test_analysis_validation_error_does_not_invent_transport_loss(self):
        self.s.state.update(connected=True,transport_connected=True)
        self.s._block_live_publication('invalid analysis')
        data=self.client.get('/api/workspace').json
        self.assertTrue(data['connection']['transport_connected']);self.assertFalse(data['connection']['analysis_ready'])
    def test_feed_error_uses_verified_transport_probe(self):
        feed=NS(transport_status=lambda:True)
        self.s._web_feed_failure(feed,'quote missing',0,threading.Event())
        self.assertTrue(self.client.get('/api/workspace').json['connection']['transport_connected'])
    def test_feed_error_can_record_disconnected_transport(self):
        feed=NS(transport_status=lambda:False)
        self.s._web_feed_failure(feed,'terminal offline',0,threading.Event())
        self.assertFalse(self.client.get('/api/workspace').json['connection']['transport_connected'])
    def test_workspace_page_is_available(self):
        r=self.client.get('/workspace');self.assertEqual(r.status_code,200);self.assertIn(b'Automatic paper trader',r.data)
    def test_history_empty_is_valid_not_fake_trades(self):
        r=self.client.get('/api/paper/history');self.assertEqual(r.status_code,200);self.assertEqual(r.json['trades'],[])
    def test_paper_worker_registered_at_startup(self):self.assertIs(self.s._web_workers.jobs['paper'],self.s._paper_loop)
    def test_display_cache_cannot_authorize_live_signal(self):
        from runtime_utils import atomic_json_write
        atomic_json_write(self.s.DATA_DIR/'last-good-workspace.json',dict(display_only=True,symbol='BTCUSD',price=100.,quote_time_utc=datetime.now(timezone.utc).isoformat(),candles={}))
        self.s.state.update(connected=False,publication_state='BLOCKED',last_success_monotonic=None)
        r=self.client.get('/api/workspace').json;self.assertTrue(r['display_only']);self.assertEqual(r['display']['price'],100.);self.assertFalse(r['publication_gate']['ready'])
    def test_blocking_execution_does_not_erase_display_cache(self):
        self.s.workspace_cache=dict(display_only=True,price=123.,candles={});self.s._block_live_publication('test outage')
        self.assertEqual(self.client.get('/api/workspace').json['display']['price'],123.)
    def test_building_separates_transport_from_analysis(self):
        self.s.state.update(connected=True,publication_state='BUILDING')
        r=self.client.get('/api/workspace').json;self.assertTrue(r['connection']['transport_connected']);self.assertFalse(r['connection']['analysis_ready']);self.assertEqual(r['connection']['label'],'Refreshing analysis')
    def test_real_execution_not_enabled(self):self.assertFalse(self.client.get('/api/workspace').json['execution']['real_enabled'])
    def test_invalid_history_page_rejected(self):self.assertEqual(self.client.get('/api/paper/history?limit=201').status_code,400)
    def test_duplicate_history_parameter_rejected(self):self.assertEqual(self.client.get('/api/paper/history?offset=1&offset=2').status_code,400)
    def test_history_does_not_depend_on_live_gate(self):
        self.s._block_live_publication('test');self.assertEqual(self.client.get('/api/paper/history').status_code,200)
    def test_cache_uses_no_live_execution_namespace(self):
        self.s.workspace_cache=dict(display_only=True,symbol='OTHER',quote_time_utc=self.s.state.get('quote_time_utc'),candles={})
        self.assertTrue(self.client.get('/api/workspace').json['display_only'])


class PaperWorkerIntegrationTests(unittest.TestCase):
    setUp=_Fixture.setUp
    signal=_Fixture.signal
    def test_background_worker_records_without_ui_or_mt5_order(self):
        import server
        self.when=datetime.now(timezone.utc)-timedelta(seconds=2);self.signal()
        snap=copy.deepcopy(self.s.snapshot)
        snap.update(connected=True,publication_state='READY',last_success_monotonic=time.monotonic(),
                    quote_time_utc=self.when.isoformat(),bid=100.,ask=100.1)
        event=threading.Event()
        with patch.object(server,'DATA_DIR',self.path),patch.object(server,'state',snap),patch.object(server,'_server_stop',event),patch.object(server,'paper_health',{}):
            thread=threading.Thread(target=server._paper_loop,args=(event,));thread.start()
            try:
                deadline=time.monotonic()+3
                found=False
                while time.monotonic()<deadline:
                    db=self.path/'paper-auto.sqlite3'
                    if db.exists():
                        try:
                            found=bool(PaperBook(db).history()['total'])
                            if found:break
                        except sqlite3.Error:pass
                    time.sleep(.02)
                self.assertTrue(found);self.assertEqual(self.b.sends,[])
            finally:event.set();thread.join(3)
            self.assertFalse(thread.is_alive())
        self.assertEqual(PaperBook(self.path/'paper-auto.sqlite3').history()['total'],1)


del _Fixture
if __name__=='__main__':unittest.main()
