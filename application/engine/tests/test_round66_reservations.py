"""Synthetic process-local reservation continuity; no broker or MT5 calls."""
import unittest
from auto_trader import Blocked, Journal, Limits
import test_desktop_v3988 as fixtures

class ReservationContinuityTests(unittest.TestCase):
    setUp=fixtures.DemoExecutionTests.setUp
    arm=fixtures.DemoExecutionTests.arm
    signal=fixtures.DemoExecutionTests.signal
    def complete_first(self):
        self.arm();row=self.signal();self.assertTrue(self.t.step());self.assertEqual(len(self.b.sends),1)
        self.b.positions=();self.signal();return row['event_id']
    def test_observed_completed_reservation_removed_blocks_next_send(self):
        event=self.complete_first()
        with self.j.db() as db:db.execute('DELETE FROM intents WHERE event=?',(event,))
        self.assertFalse(self.t.step());self.assertFalse(self.t.armed);self.assertEqual(len(self.b.sends),1)
    def test_observed_risk_change_blocks_next_send(self):
        for amount in [0.1,99.0]:
            with self.subTest(amount=amount):
                self.setUp();event=self.complete_first()
                with self.j.db() as db:db.execute('UPDATE intents SET risk=? WHERE event=?',(amount,event))
                self.assertFalse(self.t.step());self.assertFalse(self.t.armed);self.assertEqual(len(self.b.sends),1)
    def test_prior_event_deleted_after_new_reservation_blocks_send(self):
        old=self.complete_first();original=self.j.reserve
        def changed(*args,**kw):
            original(*args,**kw)
            with self.j.db() as db:db.execute('DELETE FROM intents WHERE event=?',(old,))
        self.j.reserve=changed
        self.assertFalse(self.t.step());self.assertFalse(self.t.armed);self.assertEqual(len(self.b.sends),1)
        with self.j.db() as db:self.assertEqual(db.execute('SELECT status FROM intents').fetchone()[0],'NOT_SENT')
    def test_prior_risk_changed_after_new_reservation_blocks_send(self):
        old=self.complete_first();original=self.j.reserve
        def changed(*args,**kw):
            original(*args,**kw)
            with self.j.db() as db:db.execute('UPDATE intents SET risk=risk+1 WHERE event=?',(old,))
        self.j.reserve=changed
        self.assertFalse(self.t.step());self.assertFalse(self.t.armed);self.assertEqual(len(self.b.sends),1)
    def test_done_and_not_sent_transitions_are_not_mistaken_for_loss(self):
        self.arm();key,day=self.t.key,self.t.day_key
        for i,status in enumerate(['DONE','NOT_SENT']):
            event=f'event-{i}';self.j.reserve(key,event,day,1,{},10000,self.limits);self.j.finish(key,event,status,{})
            self.j.day(key,day,10000,self.limits)
        with self.j.db() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM intents').fetchone()[0],2)
    def test_new_instance_cannot_infer_an_earlier_deleted_record(self):
        event=self.complete_first();self.t.stop()
        with self.j.db() as db:db.execute('DELETE FROM intents WHERE event=?',(event,))
        other=Journal(self.j.path)
        # Deliberately document the limitation, not a guarantee of safety.
        self.assertEqual(other.day(self.t.key,self.t.day_key,10000,self.limits)[0],10000)
    def test_missing_record_can_be_detected_after_it_was_read_on_restart(self):
        event=self.complete_first();self.t.stop();other=Journal(self.j.path)
        other.day(self.t.key,self.t.day_key,10000,self.limits)
        with self.j.db() as db:db.execute('DELETE FROM intents WHERE event=?',(event,))
        with self.assertRaises(Blocked):other.day(self.t.key,self.t.day_key,10000,self.limits)
    def test_ten_valid_intents_fit_hard_cap_and_eleven_are_fault(self):
        limits=Limits(.25,1,5,10);key='test';day='2026-10-20';self.j.day(key,day,10000,limits)
        for i in range(10):self.j.reserve(key,str(i),day,1,{},10000,limits);self.j.finish(key,str(i),'DONE',{})
        self.j.day(key,day,10000,limits)
        with self.j.db() as db:db.execute("INSERT INTO intents VALUES (?,?,?,?,?,?,?,?)",(key,'extra',day,1,'DONE','{}','{}','x'))
        with self.assertRaises(Blocked):self.j.day(key,day,10000,limits)
    def test_invalid_prior_event_identity_is_fault(self):
        self.j.day('key','2026-10-20',10000,self.limits)
        with self.j.db() as db:db.execute("INSERT INTO intents VALUES (?,?,?,?,?,?,?,?)",('key','', '2026-10-20',1,'DONE','{}','{}','x'))
        with self.assertRaises(Blocked):self.j.day('key','2026-10-20',10000,self.limits)
    def test_invalid_new_event_identity_is_not_reserved(self):
        self.j.day('key','2026-10-20',10000,self.limits)
        for event in (None, '', '  ', 5):
            with self.subTest(event=event),self.assertRaises(Blocked):self.j.reserve('key',event,'2026-10-20',1,{},10000,self.limits)
        with self.j.db() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM intents').fetchone()[0],0)

if __name__=='__main__':unittest.main()
