"""Synthetic calendar validation and demo boundary tests; no broker calls."""
from datetime import timedelta
from pathlib import Path
import unittest
from auto_trader import Blocked
import test_desktop_v3988 as fixtures

class CalendarDemoTests(unittest.TestCase):
    setUp=fixtures.DemoExecutionTests.setUp
    arm=fixtures.DemoExecutionTests.arm
    signal=fixtures.DemoExecutionTests.signal
    def write(self, rows):
        (self.path/'news_calendar.csv').write_text('time_utc,currency,impact,title\n'+rows,encoding='utf-8')
    def row(self,currency='USD',impact='HIGH',when=None):
        return f'{(when or self.when).isoformat()},{currency},{impact},Synthetic event\n'
    def test_typos_and_invalid_codes_block_arming(self):
        for currency,impact in [('USD','HGIH'),('BTC','H'),('usd','MED'),('US','HIGH'),('USD1','HIGH'),('UŚD','HIGH'),('EUR','URGENT')]:
            with self.subTest(currency=currency,impact=impact):
                self.write(self.row(currency,impact))
                with self.assertRaises(Blocked):self.arm()
                self.assertFalse(self.t.armed);self.assertFalse(self.b.sends)
    def test_unrelated_and_old_invalid_rows_are_not_ignored(self):
        self.write(self.row('EUR','UNKNOWN',self.when-timedelta(days=200)))
        with self.assertRaises(Blocked):self.arm()
    def test_high_blocks_and_valid_nonblocking_values_allow(self):
        for impact in ['LOW','MEDIUM']:
            with self.subTest(impact=impact):
                self.write(self.row('usd',impact.lower())+self.row('EUR','HIGH'))
                self.arm();self.assertTrue(self.t.armed);self.t.stop()
        self.write(self.row('BTC','HIGH'))
        with self.assertRaises(Blocked):self.arm()
    def test_header_only_remains_valid_but_does_not_certify_news(self):
        self.write('');self.arm();self.assertTrue(self.t.armed);self.assertFalse(self.b.sends)
    def test_bad_impact_after_arming_blocks(self):
        self.arm();self.signal();self.write(self.row(impact='HGIH'))
        self.assertFalse(self.t.step());self.assertFalse(self.t.armed);self.assertFalse(self.b.sends)
    def test_bad_impact_during_order_check_blocks(self):
        self.arm();self.signal();self.b.on_check=lambda:self.write(self.row(impact='HGIH'))
        self.assertFalse(self.t.step());self.assertFalse(self.t.armed);self.assertFalse(self.b.sends)
    def test_bad_impact_after_reservation_records_not_sent(self):
        self.arm();self.signal();original=self.j.reserve
        def replace(*args,**kwargs):
            original(*args,**kwargs);self.write(self.row(impact='HGIH'))
        self.j.reserve=replace
        self.assertFalse(self.t.step());self.assertFalse(self.t.armed);self.assertFalse(self.b.sends)
        with self.j.db() as db:self.assertEqual(db.execute('SELECT status FROM intents').fetchone()[0],'NOT_SENT')
    def test_high_window_boundaries_are_inclusive(self):
        for minutes,blocked in [(-31,False),(-30,True),(0,True),(30,True),(31,False)]:
            with self.subTest(minutes=minutes):
                self.write(self.row(when=self.when+timedelta(minutes=minutes)))
                if blocked:
                    with self.assertRaises(Blocked):self.arm()
                else:
                    self.arm();self.assertTrue(self.t.armed);self.t.stop()
    def test_three_letter_typo_cannot_be_identified(self):
        # Format validation is not a curated currency registry or news feed.
        self.write(self.row('USX','HIGH'));self.arm();self.assertTrue(self.t.armed)

if __name__=='__main__':unittest.main()
