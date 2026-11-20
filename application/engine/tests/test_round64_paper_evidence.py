"""Synthetic quote/outcome evidence consistency; no record repair or broker I/O."""
import unittest
import test_desktop_v3992 as fixtures

class PaperOutcomeEvidenceTests(unittest.TestCase):
    setUp=fixtures.PaperTests.setUp
    signal=fixtures.PaperTests.signal
    prepare=fixtures.PaperTests.prepare
    process=fixtures.PaperTests.process
    advance=fixtures.PaperTests.advance
    def close(self,side,outcome):
        self.prepare(side);self.process()
        quotes={('BUY','WIN'):(125.1,125.2),('BUY','LOSS'):(89,89.1),('SELL','WIN'):(74.8,75),('SELL','LOSS'):(109.95,110.05)}
        bid,ask=quotes[side,outcome];self.advance(bid=bid,ask=ask);self.process()
        return self.book.history()['trades'][0]
    def test_valid_buy_and_sell_outcomes_remain_readable(self):
        for side,outcome in [('BUY','WIN'),('BUY','LOSS'),('SELL','WIN'),('SELL','LOSS')]:
            with self.subTest(side=side,outcome=outcome):
                # Independent databases avoid fixture reuse and event deduplication.
                self.setUp();self.assertEqual(self.close(side,outcome)['status'],outcome)
    def test_win_sample_must_reach_target_for_both_sides(self):
        for side,bad in [('BUY',124),('SELL',76)]:
            with self.subTest(side=side):
                self.setUp();self.close(side,'WIN')
                with self.book.db() as db:db.execute('UPDATE paper_trades SET current_price=?',(bad,))
                with self.assertRaises(ValueError):self.book.history(outcome='LOSS')
                with self.book.db() as db:self.assertEqual(db.execute('SELECT current_price FROM paper_trades').fetchone()[0],bad)
    def test_loss_exit_must_equal_observed_sample(self):
        for side,bad in [('BUY',88),('SELL',111)]:
            with self.subTest(side=side):
                self.setUp();self.close(side,'LOSS')
                with self.book.db() as db:db.execute('UPDATE paper_trades SET current_price=?',(bad,))
                with self.assertRaises(ValueError):self.book.history(outcome='WIN')
                with self.book.db() as db:self.assertEqual(db.execute('SELECT current_price FROM paper_trades').fetchone()[0],bad)
    def test_inconclusive_still_has_no_fabricated_exit(self):
        self.prepare();self.process();self.advance(40,bid=130,ask=130.1);self.process()
        row=self.book.history()['trades'][0];self.assertEqual(row['status'],'INCONCLUSIVE');self.assertIsNone(row['exit_price'])

if __name__=='__main__':unittest.main()
