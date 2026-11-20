"""Safety-boundary regressions using temporary data and a fake broker only."""
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime, timezone
import integrity_check
from news_gate import NewsGate
from auto_trader import Journal, Blocked
import test_desktop_v3988 as fixtures

NOW = datetime(2026, 10, 20, 12, tzinfo=timezone.utc)

class CalendarBoundaryTests(unittest.TestCase):
    def test_optional_absence_is_backward_compatible(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(NewsGate.from_csv(Path(tmp)/'missing').evaluate(NOW).blocked)
    def test_required_absence_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                NewsGate.from_csv(Path(tmp)/'missing', required=True)
    def test_required_header_and_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'calendar.csv'
            p.write_text('time_utc,currency,impact,title\n2026-10-20T12:00:00+00:00,USD,HIGH,Event\n')
            self.assertTrue(NewsGate.from_csv(p, required=True).evaluate(NOW).blocked)
            p.write_text('time_utc,currency,impact,title\n')
            self.assertFalse(NewsGate.from_csv(p, required=True).evaluate(NOW).blocked)
    def test_required_does_not_use_existence_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'missing'
            with patch.object(Path, 'exists', side_effect=AssertionError('must not precheck')):
                with self.assertRaises(FileNotFoundError): NewsGate.from_csv(p, required=True)

class ExecutionBoundaryTests(unittest.TestCase):
    setUp = fixtures.DemoExecutionTests.setUp
    arm = fixtures.DemoExecutionTests.arm
    signal = fixtures.DemoExecutionTests.signal
    def test_missing_calendar_on_arm_blocks(self):
        (self.path/'news_calendar.csv').unlink()
        with self.assertRaises(Blocked): self.arm()
        self.assertFalse(self.t.armed)
        self.assertFalse(self.b.sends)
    def test_calendar_deleted_between_check_and_open_blocks(self):
        calendar=self.path/'news_calendar.csv'
        def disappear(_):
            calendar.unlink()
            return True
        with patch.object(Path, 'is_file', disappear):
            with self.assertRaises(Blocked): self.arm()
        self.assertFalse(self.t.armed); self.assertFalse(self.b.sends)
    def test_calendar_directory_blocks_arming(self):
        calendar=self.path/'news_calendar.csv'; calendar.unlink(); calendar.mkdir()
        with self.assertRaises(Blocked): self.arm()
        self.assertFalse(self.t.armed); self.assertFalse(self.b.sends)
    def test_calendar_removed_at_final_boundary_blocks(self):
        self.arm(); self.signal()
        self.b.on_check=lambda: (self.path/'news_calendar.csv').unlink()
        self.assertFalse(self.t.step()); self.assertFalse(self.t.armed); self.assertFalse(self.b.sends)
    def test_calendar_removed_after_reservation_never_sends(self):
        self.arm(); self.signal()
        original=self.j.reserve
        def remove_after(*args,**kwargs):
            original(*args,**kwargs); (self.path/'news_calendar.csv').unlink()
        self.j.reserve=remove_after
        self.assertFalse(self.t.step()); self.assertFalse(self.t.armed); self.assertFalse(self.b.sends)
        with self.j.db() as db: self.assertEqual(db.execute('SELECT status FROM intents').fetchone()[0], 'NOT_SENT')
    def test_deleted_journal_never_recreated_during_session(self):
        self.arm(); self.signal(); self.j.path.unlink()
        self.assertFalse(self.t.step()); self.assertFalse(self.t.armed); self.assertFalse(self.b.sends)
        self.assertFalse(self.j.path.exists())
    def test_journal_disappears_after_reservation_never_sends(self):
        self.arm(); self.signal()
        original=self.j.reserve
        def remove_after(*args,**kwargs):
            original(*args,**kwargs); self.j.path.unlink()
        self.j.reserve=remove_after
        self.assertFalse(self.t.step()); self.assertFalse(self.t.armed); self.assertFalse(self.b.sends)
        self.assertFalse(self.j.path.exists())
    def test_changed_reserved_intent_never_sends(self):
        self.arm(); self.signal()
        original=self.j.reserve
        def change_after(*args,**kwargs):
            original(*args,**kwargs)
            with self.j.db() as db: db.execute("UPDATE intents SET risk=risk+1")
        self.j.reserve=change_after
        self.assertFalse(self.t.step()); self.assertFalse(self.t.armed); self.assertFalse(self.b.sends)
        with self.j.db() as db: self.assertEqual(db.execute('SELECT status FROM intents').fetchone()[0], 'NOT_SENT')
    def test_deleted_journal_read_and_write_do_not_create(self):
        p=self.j.path; p.unlink()
        for action in (lambda:self.j.assert_clear('key'), lambda:self.j.day('key','2026-10-20',10000,self.limits)):
            with self.assertRaises(sqlite3.Error): action()
            self.assertFalse(p.exists())
    def test_uri_special_characters_and_reopen(self):
        p=self.path/'journal ? # ü.sqlite3'; j=Journal(p)
        j.day('key','2026-10-20',10000,self.limits)
        self.assertEqual(Journal(p).day('key','2026-10-20',10000,self.limits)[0],10000)

class IntegrityOutputTests(unittest.TestCase):
    def test_skipped_checks_are_not_presented_as_verified_state(self):
        result={'ok':True,'checks':{'scanner_database':{'ok':True,'skipped':True}}}
        with patch.object(integrity_check,'run_all',return_value=result), patch('sys.stdout',new_callable=io.StringIO) as out:
            self.assertEqual(integrity_check.main(),0)
        self.assertIn('SKIP  scanner_database',out.getvalue())
        self.assertIn('unlisted state are not verified',out.getvalue())

if __name__=='__main__': unittest.main()
