"""Synthetic final journal checks: no terminal, real account or broker calls."""
import unittest
from auto_trader import Blocked
import test_desktop_v3988 as fixtures

class FinalJournalBoundaryTests(unittest.TestCase):
    setUp = fixtures.DemoExecutionTests.setUp
    arm = fixtures.DemoExecutionTests.arm
    signal = fixtures.DemoExecutionTests.signal

    def inject_after_reservation(self, *, account=None, day=None, status='DONE', risk=1):
        original = self.j.reserve
        def injected(*args, **kwargs):
            original(*args, **kwargs)
            with self.j.db() as db:
                db.execute('INSERT INTO intents VALUES (?,?,?,?,?,?,?,?)',
                    (account or self.t.key, 'injected-event', day or self.t.day_key,
                     risk, status, '{}', '{}', 'fixture'))
        self.j.reserve = injected

    def assert_blocked(self):
        self.assertFalse(self.t.step())
        self.assertFalse(self.t.armed)
        self.assertEqual(self.b.sends, [])
        with self.j.db() as db:
            self.assertEqual(db.execute("SELECT status FROM intents WHERE event != 'injected-event'").fetchone()[0], 'NOT_SENT')

    def test_new_completed_same_day_is_rejected_even_under_cap(self):
        self.arm(); self.signal(); self.inject_after_reservation(status='DONE'); self.assert_blocked()
    def test_new_not_sent_same_day_is_rejected(self):
        self.arm(); self.signal(); self.inject_after_reservation(status='NOT_SENT'); self.assert_blocked()
    def test_new_pending_same_day_is_rejected(self):
        self.arm(); self.signal(); self.inject_after_reservation(status='INTENT'); self.assert_blocked()
    def test_unresolved_earlier_day_is_rejected(self):
        self.arm(); self.signal(); self.inject_after_reservation(day='2026-10-19',status='REVIEW'); self.assert_blocked()
    def test_pending_earlier_day_is_rejected(self):
        self.arm(); self.signal(); self.inject_after_reservation(day='2026-10-19',status='INTENT'); self.assert_blocked()
    def test_completed_other_day_does_not_change_current_reservation_set(self):
        self.arm(); self.signal(); self.inject_after_reservation(day='2026-10-19',status='DONE')
        self.assertTrue(self.t.step()); self.assertEqual(len(self.b.sends),1)
    def test_unresolved_other_account_is_outside_current_account(self):
        self.arm(); self.signal(); self.inject_after_reservation(account='different-account',status='REVIEW')
        self.assertTrue(self.t.step()); self.assertEqual(len(self.b.sends),1)
    def test_verify_without_observed_reservation_fails_closed(self):
        self.arm(); key,day=self.t.key,self.t.day_key
        self.j.reserve(key,'synthetic',day,1,{},10000,self.limits)
        self.j._known_usage.clear()
        with self.assertRaises(Blocked):
            self.j.verify_reserved(key,'synthetic',day,1,{},(10000.,1.,3))

if __name__ == '__main__': unittest.main()
