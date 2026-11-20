"""Synthetic journal-loss and changed-anchor tests. No broker/terminal I/O."""
import sqlite3, unittest
from unittest.mock import patch
from auto_trader import Journal, Blocked
import test_desktop_v3988 as fixtures

class DailyAnchorTests(unittest.TestCase):
    setUp=fixtures.DemoExecutionTests.setUp
    arm=fixtures.DemoExecutionTests.arm
    signal=fixtures.DemoExecutionTests.signal
    def delete_anchor(self):
        with self.j.db() as db:db.execute('DELETE FROM days WHERE account=? AND day=?',(self.t.key,self.t.day_key))
    def anchor_count(self):
        with self.j.db() as db:return db.execute('SELECT COUNT(*) FROM days').fetchone()[0]
    def test_fresh_day_is_initialized_and_tightens_without_increase(self):
        first=self.j.day('key','2026-10-20',10000,self.limits)
        again=self.j.day('key','2026-10-20',12000,self.limits)
        self.assertEqual(first,again);self.assertEqual(first[0],10000)
    def test_deleted_anchor_after_arm_is_not_recreated_even_without_intents(self):
        self.arm();self.signal();self.delete_anchor()
        self.assertFalse(self.t.step());self.assertFalse(self.t.armed);self.assertFalse(self.b.sends);self.assertEqual(self.anchor_count(),0)
    def test_deleted_anchor_cannot_be_reset_by_rearming_same_journal(self):
        self.arm();self.t.stop();self.delete_anchor();self.b.account.equity=20000
        with self.assertRaises(Blocked):self.arm()
        self.assertEqual(self.anchor_count(),0);self.assertFalse(self.b.sends)
    def test_observed_anchor_change_or_loosened_limits_block_next_step(self):
        for field,value in [('equity',20000),('equity',9000),('loss_pct',2),('max_trades',5)]:
            with self.subTest(field=field,value=value):
                self.setUp();self.arm();self.signal()
                with self.j.db() as db:db.execute('UPDATE days SET '+field+'=?',(value,))
                self.assertFalse(self.t.step());self.assertFalse(self.t.armed);self.assertFalse(self.b.sends)
    def test_concurrent_tightening_is_kept_and_can_be_observed(self):
        self.arm();self.signal()
        with self.j.db() as db:db.execute('UPDATE days SET loss_pct=0.8,max_trades=2')
        self.assertTrue(self.t.step());self.assertEqual(len(self.b.sends),1)
        with self.j.db() as db:self.assertEqual(db.execute('SELECT loss_pct,max_trades FROM days').fetchone(),(0.8,2))
    def test_surviving_intent_blocks_recreation_after_restart(self):
        self.arm();self.signal();self.assertTrue(self.t.step());self.t.stop();self.delete_anchor()
        reopened=Journal(self.j.path)
        with self.assertRaises(Blocked):reopened.day(self.t.key,self.t.day_key,20000,self.limits)
        self.assertEqual(self.anchor_count(),0)
    def test_surviving_not_sent_reservation_also_blocks_restart_reset(self):
        self.arm();self.signal()
        def reject_after_check():
            self.b.tick=lambda:dict(bid=101.,ask=101.1,time=self.when,mid=101.05,spread=.1)
        original=self.j.reserve
        def altered(*args,**kwargs):original(*args,**kwargs);reject_after_check()
        self.j.reserve=altered
        self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
        with self.j.db() as db:self.assertEqual(db.execute('SELECT status FROM intents').fetchone()[0],'NOT_SENT')
        self.delete_anchor();reopened=Journal(self.j.path)
        with self.assertRaises(Blocked):reopened.day(self.t.key,self.t.day_key,20000,self.limits)
        self.assertEqual(self.anchor_count(),0)
    def test_different_account_or_day_may_initialize(self):
        self.arm();self.signal();self.assertTrue(self.t.step());self.t.stop();self.delete_anchor();reopened=Journal(self.j.path)
        self.assertEqual(reopened.day('other',self.t.day_key,10000,self.limits)[0],10000)
        self.assertEqual(reopened.day(self.t.key,'2026-10-21',10000,self.limits)[0],10000)
    def test_anchor_deleted_after_reservation_cannot_send(self):
        self.arm();self.signal();original=self.j.reserve
        def altered(*args,**kwargs):original(*args,**kwargs);self.delete_anchor()
        self.j.reserve=altered
        self.assertFalse(self.t.step());self.assertFalse(self.t.armed);self.assertFalse(self.b.sends);self.assertEqual(self.anchor_count(),0)
        with self.j.db() as db:self.assertEqual(db.execute('SELECT status FROM intents').fetchone()[0],'NOT_SENT')
    def test_each_anchor_field_changed_after_reservation_cannot_send(self):
        for field,value in [('equity',20000),('loss_pct',0.5),('loss_pct',2),('max_trades',2)]:
            with self.subTest(field=field,value=value):
                self.setUp();self.arm();self.signal();original=self.j.reserve
                def altered(*args,**kwargs):
                    original(*args,**kwargs)
                    with self.j.db() as db:db.execute('UPDATE days SET '+field+'=?',(value,))
                self.j.reserve=altered
                self.assertFalse(self.t.step());self.assertFalse(self.t.armed);self.assertFalse(self.b.sends)
                with self.j.db() as db:self.assertEqual(db.execute('SELECT status FROM intents').fetchone()[0],'NOT_SENT')
    def test_slow_final_verification_cannot_extend_execution_lease(self):
        self.arm();self.signal();original=self.j.verify_reserved;checked=[]
        def slow(*args):
            result=original(*args);checked.append(True);return result
        self.j.verify_reserved=slow
        # Model elapsed monotonic time deterministically; other fixtures may
        # replace the process-global sleep function, so sleeping is unreliable.
        with patch('auto_trader.time.monotonic',side_effect=[100.,103.]):
            self.assertFalse(self.t.step())
        self.assertEqual(checked,[True]);self.assertFalse(self.t.armed);self.assertFalse(self.b.sends)
        with self.j.db() as db:self.assertEqual(db.execute('SELECT status FROM intents').fetchone()[0],'NOT_SENT')
    def test_intent_and_daily_anchor_read_in_one_transaction(self):
        self.arm();self.signal();stmts=[];original=self.j.db
        # Capture statements only while the final verification reads.
        verify=self.j.verify_reserved
        def checked(*args):
            from contextlib import contextmanager
            @contextmanager
            def traced(*a,**k):
                with original(*a,**k) as db:db.set_trace_callback(stmts.append);yield db
            with patch.object(self.j,'db',traced):return verify(*args)
        self.j.verify_reserved=checked
        self.assertTrue(self.t.step());idx=next(i for i,s in enumerate(stmts) if s.startswith('SELECT'))
        self.assertTrue(any(s.startswith('BEGIN') for s in stmts[:idx]));self.assertEqual(sum(s.startswith('SELECT') for s in stmts),4)
    def test_intact_restart_preserves_existing_anchor(self):
        self.arm();self.t.stop();other=Journal(self.j.path)
        result=other.day(self.t.key,self.t.day_key,20000,self.limits)
        self.assertEqual(result[0],10000)

if __name__=='__main__':unittest.main()
