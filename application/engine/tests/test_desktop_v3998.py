"""Synthetic paper metadata integrity; no native broker calls."""
import unittest
from unittest.mock import patch
from test_desktop_v3992 import PaperTests as _Fixture
from paper_book import PaperBook

class RecordIdentityTests(unittest.TestCase):
    setUp=_Fixture.setUp
    signal=_Fixture.signal
    prepare=_Fixture.prepare
    process=_Fixture.process
    advance=_Fixture.advance
    trades=_Fixture.trades
    def opened(self):self.prepare();self.process()
    def change(self,key,value):
        assert key in ('id','timeframe')
        with self.book.db() as db:db.execute('UPDATE paper_trades SET '+key+'=?',(value,))
    def test_unsupported_timeframe_off_page_blocks_totals(self):
        self.opened();self.change('timeframe','H13')
        with self.assertRaises(ValueError):self.book.history(limit=1,offset=1)
    def test_unknown_filtered_out_timeframe_blocks_totals(self):
        self.opened();self.change('timeframe','WRONG')
        with self.assertRaises(ValueError):self.book.history(outcome='WIN')
    def test_zero_record_id_blocks_history(self):
        self.opened();self.change('id',0)
        with self.assertRaises(ValueError):self.book.history()
    def test_negative_off_page_id_blocks_history(self):
        self.opened();self.change('id',-5)
        with self.assertRaises(ValueError):self.book.history(limit=1,offset=1)
    def test_unsafe_browser_integer_id_blocks_history(self):
        self.opened();self.change('id',9007199254740992)
        with self.assertRaises(ValueError):self.book.history()
    def test_largest_exact_browser_id_is_readable(self):
        self.opened();self.change('id',9007199254740991)
        self.assertEqual(self.book.history()['trades'][0]['id'],9007199254740991)
    def test_all_supported_timeframes_remain_readable(self):
        self.opened()
        for frame in ('M1','M5','M15','M30','H1','H4','D1','W1'):
            with self.subTest(frame=frame):
                self.change('timeframe',frame);self.assertEqual(self.book.history()['trades'][0]['timeframe'],frame)
    def test_http_corrupt_off_page_metadata_is_unavailable(self):
        import server
        self.opened();self.change('timeframe','H13')
        with patch.object(server,'_get_paper_book',return_value=self.book):r=server.app.test_client().get('/api/paper/history?limit=1&offset=1')
        self.assertEqual(r.status_code,503)
    def assert_no_mutation_on_bad_open(self,key,value):
        self.opened();self.change(key,value)
        with self.book.db() as db:before=[tuple(r) for r in db.execute('SELECT * FROM paper_quotes')]
        self.advance(bid=130.,ask=130.1)
        with self.assertRaises(ValueError):self.process()
        with self.book.db() as db:
            self.assertEqual([tuple(r) for r in db.execute('SELECT * FROM paper_quotes')],before)
            self.assertEqual(db.execute('SELECT status FROM paper_trades').fetchone()[0],'OPEN')
        self.assertEqual(self.b.sends,[])
    def test_unknown_open_timeframe_rolls_back_quote_and_outcome(self):self.assert_no_mutation_on_bad_open('timeframe','H13')
    def test_invalid_open_id_rolls_back_quote_and_outcome(self):self.assert_no_mutation_on_bad_open('id',0)

del _Fixture
