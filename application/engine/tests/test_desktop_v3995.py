"""Offline adjacent recovery/provenance checks. No native terminal or orders."""
import unittest,copy,tempfile
from pathlib import Path
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace as NS
from unittest.mock import patch,Mock
from test_desktop_v3992 import PaperTests as _Fixture
from runtime_utils import atomic_json_write

class PaperChronologyTests(unittest.TestCase):
    setUp=_Fixture.setUp
    signal=_Fixture.signal
    prepare=_Fixture.prepare
    process=_Fixture.process
    advance=_Fixture.advance
    trades=_Fixture.trades
    def opened(self):self.prepare();self.process()
    def test_source_switch_cannot_persist_close_before_entry(self):
        self.opened();self.snap['account']['server']='Other-Synthetic-Demo';self.advance(-1)
        with self.assertRaises(ValueError):self.process()
        self.assertEqual(self.trades()[0]['status'],'OPEN')
    def test_last_quote_before_open_requires_review(self):
        self.opened()
        with self.book.db() as db:db.execute('UPDATE paper_trades SET last_quote_utc=?',((self.when-timedelta(days=1)).isoformat(),))
        with self.assertRaises(ValueError):self.book.history()
    def test_closed_before_open_requires_review(self):
        self.opened();self.advance(bid=130.,ask=130.1);self.process()
        with self.book.db() as db:db.execute('UPDATE paper_trades SET closed_utc=?',((self.when-timedelta(days=1)).isoformat(),))
        with self.assertRaises(ValueError):self.book.history()
    def test_close_disagrees_with_last_quote_requires_review(self):
        self.opened();self.advance(bid=130.,ask=130.1);self.process()
        with self.book.db() as db:db.execute('UPDATE paper_trades SET closed_utc=?',((self.when+timedelta(seconds=1)).isoformat(),))
        with self.assertRaises(ValueError):self.book.history()
    def test_win_below_target_requires_review_even_with_consistent_r(self):
        self.opened();self.advance(bid=130.,ask=130.1);self.process()
        with self.book.db() as db:db.execute("UPDATE paper_trades SET exit_price=110,pnl_r=(110-entry)/(entry-sl)")
        with self.assertRaises(ValueError):self.book.history()
    def test_loss_before_stop_requires_review_even_with_consistent_r(self):
        self.opened();self.advance(bid=89.,ask=89.1);self.process()
        with self.book.db() as db:db.execute("UPDATE paper_trades SET exit_price=95,pnl_r=(95-entry)/(entry-sl)")
        with self.assertRaises(ValueError):self.book.history()
    def test_quote_chronology_failure_rolls_back_cursor(self):
        self.opened()
        with self.book.db() as db:
            before=db.execute('SELECT observed_utc FROM paper_quotes').fetchone()[0]
            db.execute('UPDATE paper_trades SET opened_utc=?',((self.when+timedelta(days=1)).isoformat(),))
        self.advance()
        with self.assertRaises(ValueError):self.process()
        with self.book.db() as db:self.assertEqual(db.execute('SELECT observed_utc FROM paper_quotes').fetchone()[0],before)

class CacheRecoveryTests(unittest.TestCase):
    def setUp(self):
        import server
        self.s=server;tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        for name,val in [('DATA_DIR',Path(tmp.name)),('workspace_cache',None),('state',copy.deepcopy(server.state))]:
            p=patch.object(server,name,val);p.start();self.addCleanup(p.stop)
        self.client=server.app.test_client();self.path=self.s.DATA_DIR/'last-good-workspace.json'
    def packet(self):
        stamp=datetime.now(timezone.utc).isoformat()
        return dict(display_only=True,symbol='BTCUSD',price=100,quote_time_utc=stamp,candles={'M15':[dict(t=stamp,o=100,h=101,l=99,c=100)]})
    def check_bad(self,p):
        atomic_json_write(self.path,p);d=self.client.get('/api/workspace').json
        self.assertIsNone(d['display']);self.assertTrue(d['storage']['display_cache_error']);self.assertIsNone(self.s.workspace_cache)
    def test_invalid_saved_price_does_not_poison_memory_cache(self):
        p=self.packet();p['price']=-1;self.check_bad(p)
    def test_invalid_saved_candles_are_reported_as_storage_fault(self):
        p=self.packet();p['candles']['M15']=[None];self.check_bad(p)
    def test_missing_saved_quote_time_is_rejected(self):
        p=self.packet();del p['quote_time_utc'];self.check_bad(p)
    def test_naive_saved_quote_time_is_rejected(self):
        p=self.packet();p['quote_time_utc']='2026-10-19T00:00:00';self.check_bad(p)
    def test_unknown_saved_timeframe_is_rejected(self):
        p=self.packet();p['candles']['WRONG']=[];self.check_bad(p)
    def test_fixed_cache_file_recovers_without_process_restart(self):
        p=self.packet();p['price']=-1;atomic_json_write(self.path,p);self.client.get('/api/workspace')
        atomic_json_write(self.path,self.packet());d=self.client.get('/api/workspace').json
        self.assertEqual(d['display']['price'],100);self.assertEqual(d['storage']['display_cache_error'],'')
    def test_valid_cache_remains_view_only(self):
        atomic_json_write(self.path,self.packet());d=self.client.get('/api/workspace').json
        self.assertEqual(d['display']['price'],100);self.assertTrue(d['display_only'])

class PaperHealthTests(unittest.TestCase):
    def run_loop(self,ready,results):
        import server
        observations=[]
        class Event:
            def is_set(self):return False
            def wait(self,timeout):
                observations.append(dict(server.paper_health));return len(observations)>=len(ready)
        gates=[({},dict(ready=r)) for r in ready]
        with patch.object(server,'paper_health',{}),patch.object(server,'_get_paper_book',return_value=NS(process=Mock(side_effect=results))),patch.object(server,'_capture_publication_light',side_effect=gates),patch.object(server,'_finish_publication',side_effect=lambda s,g:g):
            server._paper_loop(Event())
        return observations
    def test_feed_outage_does_not_clear_unresolved_paper_storage_error(self):
        d=self.run_loop([True,False],[OSError('disk unavailable')]);self.assertFalse(d[1]['running']);self.assertIn('disk unavailable',d[1]['error'])
    def test_rejected_publication_does_not_claim_storage_recovered(self):
        d=self.run_loop([True,True],[OSError('disk unavailable'),False]);self.assertIn('disk unavailable',d[1]['error'])
    def test_successful_processing_clears_prior_storage_error(self):
        d=self.run_loop([True,True],[OSError('disk unavailable'),True]);self.assertTrue(d[1]['running']);self.assertEqual(d[1]['error'],'')

del _Fixture
if __name__=='__main__':unittest.main()
