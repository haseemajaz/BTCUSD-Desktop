"""Session calendar binding regressions using a synthetic broker only."""
import io
import unittest
from datetime import timedelta
from auto_trader import Blocked, MAX_CALENDAR_BYTES
from news_gate import NewsGate
import test_desktop_v3988 as fixtures

HEADER = 'time_utc,currency,impact,title\n'
class CalendarSnapshotTests(unittest.TestCase):
    setUp = fixtures.DemoExecutionTests.setUp
    arm = fixtures.DemoExecutionTests.arm
    signal = fixtures.DemoExecutionTests.signal

    def write(self, text): (self.path/'news_calendar.csv').write_text(text, encoding='utf-8')
    def benign(self): return HEADER + '2026-10-20T15:00:00+00:00,USD,LOW,Outside window\n'
    def check_no_send(self, reserved=False):
        self.assertFalse(self.t.step()); self.assertFalse(self.t.armed); self.assertEqual(self.b.sends, [])
        if reserved:
            with self.j.db() as db:self.assertEqual(db.execute('SELECT status FROM intents').fetchone()[0], 'NOT_SENT')
    def test_unchanged_calendar_can_send(self):
        self.arm();self.signal();self.assertTrue(self.t.step());self.assertEqual(len(self.b.sends),1)
    def test_identical_rewrite_is_allowed(self):
        self.arm();self.signal();self.write(HEADER);self.assertTrue(self.t.step())
    def test_valid_change_after_arm_disarms(self):
        self.arm();self.signal();self.write(self.benign());self.check_no_send()
        self.assertIn('changed since setup',self.t.reason)
    def test_removed_high_future_event_is_detected(self):
        self.write(HEADER+'2026-10-20T15:00:00+00:00,USD,HIGH,Future event\n')
        self.arm();self.signal();self.write(HEADER);self.check_no_send()
    def test_change_during_arm_blocks(self):
        original=self.s.capture
        def capture():
            result=original();self.write(self.benign());return result
        self.s.capture=capture
        with self.assertRaisesRegex(Blocked,'changed since setup'):self.arm()
        self.assertFalse(self.t.armed);self.assertEqual(self.b.sends,[])
    def test_change_at_order_check_blocks(self):
        self.arm();self.signal();self.b.on_check=lambda:self.write(self.benign());self.check_no_send()
    def test_change_after_reservation_records_not_sent(self):
        self.arm();self.signal();original=self.j.reserve
        def reserve(*args,**kwargs):original(*args,**kwargs);self.write(self.benign())
        self.j.reserve=reserve;self.check_no_send(reserved=True)
    def test_change_during_final_risk_calculation_blocks(self):
        self.arm();self.signal();original=self.b.order_calc_margin;calls=[0]
        def margin(*args):
            calls[0]+=1
            if calls[0]==2:self.write(self.benign())
            return original(*args)
        self.b.order_calc_margin=margin;self.check_no_send(reserved=True)
    def test_change_after_journal_final_read_blocks(self):
        self.arm();self.signal();original=self.j.verify_reserved
        def verify(*args):original(*args);self.write(self.benign())
        self.j.verify_reserved=verify;self.check_no_send(reserved=True)
    def test_slow_last_calendar_check_expires_execution_lease(self):
        self.arm();self.signal();original=self.t._news;calls=[0]
        def news(now):
            calls[0]+=1;result=original(now)
            if calls[0]==4:self.when+=timedelta(seconds=20)
            return result
        self.t._news=news;self.check_no_send(reserved=True);self.assertEqual(calls[0],4)
    def test_rearming_after_review_binds_new_file(self):
        self.arm();self.signal();self.write(self.benign());self.check_no_send()
        self.arm();self.signal();self.assertTrue(self.t.step());self.assertEqual(len(self.b.sends),1)
    def test_oversized_file_blocks_arm(self):
        (self.path/'news_calendar.csv').write_bytes(b'x'*(MAX_CALENDAR_BYTES+1))
        with self.assertRaisesRegex(Blocked,'1 MiB'):self.arm()
        self.assertFalse(self.t.armed)
    def test_bom_and_quoted_multiline_are_parsed_from_same_snapshot(self):
        (self.path/'news_calendar.csv').write_bytes(('\ufeff'+HEADER+'2026-10-20T15:00:00Z,USD,LOW,"First line\nSecond line"\n').encode('utf-8'))
        self.arm();self.signal();self.assertTrue(self.t.step())
    def test_stream_and_file_parser_use_same_strict_rules(self):
        for text in [HEADER,HEADER+'2026-10-20T15:00:00Z,USD,LOW,"bad\n']:
            with self.subTest(text=text):
                self.write(text)
                if 'bad' in text:
                    with self.assertRaises(ValueError): NewsGate.from_stream(io.StringIO(text,newline=''))
                    with self.assertRaises(ValueError): NewsGate.from_csv(self.path/'news_calendar.csv', required=True)
                else:
                    self.assertEqual(NewsGate.from_stream(io.StringIO(text,newline='')).events,NewsGate.from_csv(self.path/'news_calendar.csv',required=True).events)
    def test_same_content_restored_before_check_is_not_detectable(self):
        # Byte fingerprints are not an audit trail or continuous file monitor.
        self.arm();self.signal();self.write(self.benign());self.write(HEADER)
        self.assertTrue(self.t.step())

if __name__ == '__main__':unittest.main()
