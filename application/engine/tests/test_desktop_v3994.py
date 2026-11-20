"""Offline fault injection. All prices/accounts are synthetic; no native orders."""
import copy,unittest,sqlite3,tempfile
from contextlib import contextmanager
from datetime import datetime,timedelta
from pathlib import Path
from unittest.mock import patch
from test_desktop_v3992 import PaperTests as _Fixture
from paper_book import PaperBook

class PaperBoundaryTests(unittest.TestCase):
    setUp=_Fixture.setUp
    signal=_Fixture.signal
    prepare=_Fixture.prepare
    process=_Fixture.process
    advance=_Fixture.advance
    trades=_Fixture.trades
    def delay_process(self,seconds):
        original=self.book.db;outer=self
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):return outer.when if tz else outer.when.replace(tzinfo=None)
        @contextmanager
        def delayed():
            with original() as db:
                outer.when+=timedelta(seconds=seconds);yield db
        with patch.object(self.book,'db',delayed),patch('paper_book.datetime',Clock),patch('live_safety.datetime',Clock):
            return self.book.process(self.snap)
    def test_database_wait_cannot_open_stale_quote(self):
        self.prepare();self.delay_process(6);self.assertEqual(self.trades(),[])
    def test_database_wait_rechecks_signal_expiry(self):
        row=self.prepare();row['expires_utc']=(self.when+timedelta(seconds=1)).isoformat()
        self.delay_process(2);self.assertEqual(self.trades(),[])
    def test_deleted_history_file_is_not_recreated_by_reader(self):
        self.prepare();self.process();self.book.path.unlink()
        with self.assertRaises(sqlite3.Error):self.book.history()
        self.assertFalse(self.book.path.exists())
    def test_deleted_history_file_is_not_recreated_by_worker(self):
        self.prepare();self.process();self.book.path.unlink();self.advance()
        with self.assertRaises(sqlite3.Error):self.process()
        self.assertFalse(self.book.path.exists())
    def test_zero_risk_corruption_is_explicit_and_rolls_back(self):
        self.prepare();self.process()
        with self.book.db() as db:db.execute('UPDATE paper_trades SET sl=entry')
        self.advance(bid=89.,ask=89.1)
        with self.assertRaisesRegex(ValueError,'record'):self.process()
        with self.book.db() as db:self.assertEqual(db.execute('SELECT status FROM paper_trades').fetchone()[0],'OPEN')
    def test_overflow_return_cannot_be_persisted(self):
        self.prepare('SELL');self.process()
        with self.book.db() as db:db.execute('UPDATE paper_trades SET entry=?,sl=?,tp=?',(1e-200,1e-200+1e-210,5e-201))
        self.advance(bid=1e308,ask=1e308)
        with self.assertRaisesRegex(ValueError,'finite'):self.process()
        with self.book.db() as db:self.assertEqual(db.execute('SELECT status FROM paper_trades').fetchone()[0],'OPEN')
    def test_unknown_outcome_cannot_be_reported_as_valid_history(self):
        self.prepare();self.process()
        with self.book.db() as db:db.execute("UPDATE paper_trades SET status='WON'")
        with self.assertRaisesRegex(ValueError,'record'):self.book.history()
    def test_nonfinite_history_return_is_rejected(self):
        self.prepare();self.process()
        with self.book.db() as db:db.execute("UPDATE paper_trades SET status='WIN',pnl_r=?,exit_price=125,closed_utc=last_quote_utc",(float('inf'),))
        with self.assertRaises(ValueError):self.book.history()
    def test_invalid_selected_off_page_record_is_rejected(self):
        self.prepare();self.process()
        with self.book.db() as db:db.execute('UPDATE paper_trades SET tp=-1')
        with self.assertRaises(ValueError):self.book.history(offset=100,selected_id=1)
    def test_corrupt_open_record_cannot_advance_quote_cursor(self):
        self.prepare();self.process()
        with self.book.db() as db:
            before=db.execute('SELECT observed_utc FROM paper_quotes').fetchone()[0]
            db.execute("UPDATE paper_trades SET side='HOLD'")
        self.advance()
        with self.assertRaises(ValueError):self.process()
        with self.book.db() as db:self.assertEqual(db.execute('SELECT observed_utc FROM paper_quotes').fetchone()[0],before)

    def test_finite_but_inconsistent_return_requires_review(self):
        self.prepare();self.process();self.advance(bid=130.,ask=130.1);self.process()
        with self.book.db() as db:db.execute('UPDATE paper_trades SET pnl_r=999')
        with self.assertRaises(ValueError):self.book.history()
        with self.book.db() as db:self.assertEqual(db.execute('SELECT pnl_r FROM paper_trades').fetchone()[0],999)
    def test_damaged_quote_cursor_cannot_resolve_from_earlier_quote(self):
        self.prepare();self.process()
        with self.book.db() as db:db.execute('UPDATE paper_quotes SET observed_utc=?',((self.when-timedelta(seconds=10)).isoformat(),))
        self.advance(-1,bid=130.,ask=130.1)
        with self.assertRaisesRegex(ValueError,'quote order'):self.process()
        self.assertEqual(self.trades()[0]['status'],'OPEN')

class PaperServiceOwnershipTests(unittest.TestCase):
    def setUp(self):
        import server
        self.s=server;self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=patch.object(server,'DATA_DIR',Path(self.tmp.name));p.start();self.addCleanup(p.stop)
        self.client=server.app.test_client()
    def test_history_api_does_not_silently_reset_deleted_database(self):
        self.assertEqual(self.client.get('/api/paper/history').status_code,200)
        path=self.s.DATA_DIR/'paper-auto.sqlite3';path.unlink()
        self.assertEqual(self.client.get('/api/paper/history').status_code,503)
        self.assertFalse(path.exists())
    def test_history_polls_do_not_repeat_full_initialization(self):
        with patch('paper_book.PaperBook',wraps=PaperBook) as factory:
            self.assertEqual(self.client.get('/api/paper/history').status_code,200)
            self.assertEqual(self.client.get('/api/paper/history').status_code,200)
        self.assertEqual(factory.call_count,1)
    def test_failed_initialization_can_retry_without_cache_poisoning(self):
        with patch('paper_book.PaperBook',side_effect=[OSError('disk busy'),PaperBook(self.s.DATA_DIR/'paper-auto.sqlite3')]):
            self.assertEqual(self.client.get('/api/paper/history').status_code,503)
            self.assertEqual(self.client.get('/api/paper/history').status_code,200)

del _Fixture
if __name__=='__main__':unittest.main()
