"""Offline full-history integrity and outcome review regression tests."""
import unittest
from unittest.mock import patch
from test_desktop_v3992 import PaperTests as _Fixture

class HistoryReviewTests(unittest.TestCase):
    setUp=_Fixture.setUp
    signal=_Fixture.signal
    prepare=_Fixture.prepare
    process=_Fixture.process
    advance=_Fixture.advance
    trades=_Fixture.trades
    def opened(self):self.prepare();self.process()
    def test_off_page_invalid_record_blocks_verified_totals(self):
        self.opened()
        with self.book.db() as db:db.execute('UPDATE paper_trades SET entry=-1')
        with self.assertRaises(ValueError):self.book.history(limit=1,offset=1)
    def test_off_page_invalid_return_blocks_verified_totals(self):
        self.opened()
        with self.book.db() as db:db.execute('UPDATE paper_trades SET pnl_r=100')
        with self.assertRaises(ValueError):self.book.history(limit=1,offset=1)
    def test_filter_open_returns_matching_rows_and_global_counts(self):
        self.opened();d=self.book.history(outcome='OPEN')
        self.assertEqual(d['matched_total'],1);self.assertEqual(d['total'],1);self.assertEqual(d['outcome'],'OPEN')
    def test_filter_win_does_not_erase_global_counts(self):
        self.opened();d=self.book.history(outcome='WIN')
        self.assertEqual(d['trades'],[]);self.assertEqual(d['matched_total'],0);self.assertEqual(d['counts'],{'OPEN':1})
    def test_filter_rejects_unknown_outcome(self):
        self.opened()
        with self.assertRaises(ValueError):self.book.history(outcome='BOGUS')
    def test_filtered_offset_uses_matching_total(self):
        self.opened();d=self.book.history(limit=1,offset=1,outcome='OPEN')
        self.assertEqual(d['trades'],[]);self.assertEqual(d['matched_total'],1)
    def test_filter_does_not_hide_invalid_unmatched_record(self):
        self.opened()
        with self.book.db() as db:db.execute('UPDATE paper_trades SET current_price=-1')
        with self.assertRaises(ValueError):self.book.history(outcome='WIN')
    def test_filter_win_after_sampled_target(self):
        self.opened();self.advance(bid=130.,ask=130.1);self.process()
        d=self.book.history(outcome='WIN');self.assertEqual(d['trades'][0]['status'],'WIN');self.assertEqual(d['matched_total'],1)
    def test_http_duplicate_filter_rejected(self):
        import server
        self.assertEqual(server.app.test_client().get('/api/paper/history?outcome=WIN&outcome=LOSS').status_code,400)
    def test_http_invalid_filter_rejected(self):
        import server
        self.assertEqual(server.app.test_client().get('/api/paper/history?outcome=garbage').status_code,400)
    def test_http_filter_passed_to_book(self):
        import server
        self.opened()
        with patch.object(server,'_get_paper_book',return_value=self.book):
            r=server.app.test_client().get('/api/paper/history?outcome=WIN')
        self.assertEqual(r.status_code,200);self.assertEqual(r.json['matched_total'],0)

del _Fixture
