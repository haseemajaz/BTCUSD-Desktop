"""Preserve primary SQLite failures; cleanup is best effort, never success."""
import unittest,sqlite3,tempfile,io
from pathlib import Path
from contextlib import redirect_stdout
from unittest.mock import Mock,patch
import database
from test_v3_9_37_legacy_persistence import signal

class BrokenNotesError(RuntimeError):
    def add_note(self,note):raise RuntimeError('note rejected')
class InterruptNotesError(RuntimeError):
    def add_note(self,note):raise KeyboardInterrupt('note interrupted')
class OperationAbort(BaseException):pass
class CleanupSpy:
    def __init__(self,real,rollback_error=None,close_error=None):
        self.real=real;self.rollback_error=rollback_error;self.close_error=close_error;self.rollback_calls=0;self.close_calls=0
    def rollback(self):
        self.rollback_calls+=1
        if self.rollback_error:raise self.rollback_error
        return self.real.rollback()
    def close(self):
        self.close_calls+=1;self.real.close()
        if self.close_error:raise self.close_error
    def __getattr__(self,key):return getattr(self.real,key)

class SQLiteCleanupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=patch.multiple(database,DB_PATH=Path(self.tmp.name)/'scanner.db',DATA_DIR=Path(self.tmp.name));p.start();self.addCleanup(p.stop)
        with redirect_stdout(io.StringIO()):database.init_db()
    def spy(self,**kwargs):
        real=database.get_conn();self.addCleanup(real.close);return CleanupSpy(real,**kwargs)
    def fails(self,primary,rollback_error=None,close_error=None):
        spy=self.spy(rollback_error=rollback_error,close_error=close_error)
        with patch.object(database,'get_conn',return_value=spy):
            try:
                with database._owned_connection() as conn:
                    conn.execute('INSERT INTO price_ticks(ts,price,bid,ask) VALUES (1,100,99,101)')
                    raise primary
            except BaseException as caught:self.assertIs(caught,primary)
            else:self.fail('Primary exception was lost')
        self.assertEqual(spy.rollback_calls,1);self.assertEqual(spy.close_calls,1)
        with database._owned_connection() as conn:self.assertEqual(conn.execute('SELECT COUNT(*) FROM price_ticks').fetchone()[0],0)
        return primary
    def test_rollback_interrupt_preserves_operation_error(self):self.fails(RuntimeError('operation'),rollback_error=KeyboardInterrupt('rollback'))
    def test_close_interrupt_preserves_operation_error(self):self.fails(RuntimeError('operation'),close_error=KeyboardInterrupt('close'))
    def test_cleanup_system_exit_preserves_operation_error(self):self.fails(RuntimeError('operation'),rollback_error=SystemExit(9),close_error=SystemExit(10))
    def test_failed_rollback_note_preserves_primary(self):self.fails(BrokenNotesError('operation'),rollback_error=OSError('rollback'))
    def test_failed_close_note_preserves_primary(self):self.fails(BrokenNotesError('operation'),close_error=OSError('close'))
    def test_interrupted_note_preserves_primary(self):self.fails(InterruptNotesError('operation'),rollback_error=OSError('rollback'),close_error=OSError('close'))
    def test_operation_interrupt_survives_cleanup_interrupt(self):self.fails(KeyboardInterrupt('operation'),rollback_error=SystemExit(9),close_error=KeyboardInterrupt('close'))
    def test_arbitrary_baseexception_preserved(self):self.fails(OperationAbort('operation'),rollback_error=KeyboardInterrupt('rollback'))
    def test_cleanup_types_are_noted_when_supported(self):
        primary=self.fails(RuntimeError('operation'),rollback_error=KeyboardInterrupt('rollback'),close_error=SystemExit(9))
        self.assertTrue(any('rollback failed: KeyboardInterrupt' in n for n in primary.__notes__))
        self.assertTrue(any('cleanup failed: SystemExit' in n for n in primary.__notes__))
    def test_ordinary_cleanup_error_contract_unchanged(self):
        primary=self.fails(RuntimeError('operation'),rollback_error=OSError('rollback'),close_error=OSError('close'))
        self.assertEqual(len(primary.__notes__),2)
    def test_unfailed_operation_closes_without_rollback(self):
        spy=self.spy()
        with patch.object(database,'get_conn',return_value=spy),database._owned_connection() as conn:self.assertEqual(conn.execute('SELECT 1').fetchone()[0],1)
        self.assertEqual(spy.close_calls,1);self.assertEqual(spy.rollback_calls,0)
    def test_close_interrupt_without_primary_propagates(self):
        spy=self.spy(close_error=KeyboardInterrupt('close'))
        with patch.object(database,'get_conn',return_value=spy),self.assertRaises(KeyboardInterrupt):
            with database._owned_connection():pass
        self.assertEqual(spy.close_calls,1)
    def test_close_ordinary_error_without_primary_propagates(self):
        spy=self.spy(close_error=OSError('close'))
        with patch.object(database,'get_conn',return_value=spy),self.assertRaises(OSError):
            with database._owned_connection():pass
        self.assertEqual(spy.close_calls,1)
    def test_initialization_primary_survives_close_interrupt(self):
        primary=RuntimeError('pragma');spy=self.spy(close_error=KeyboardInterrupt('close'));spy.execute=Mock(side_effect=primary)
        with patch.object(database.sqlite3,'connect',return_value=spy):
            try:database.get_conn()
            except BaseException as caught:self.assertIs(caught,primary)
            else:self.fail('Initialization error lost')
        self.assertEqual(spy.close_calls,1)
    def test_initialization_primary_survives_bad_note(self):
        primary=BrokenNotesError('pragma');spy=self.spy(close_error=OSError('close'));spy.execute=Mock(side_effect=primary)
        with patch.object(database.sqlite3,'connect',return_value=spy):
            try:database.get_conn()
            except BaseException as caught:self.assertIs(caught,primary)
            else:self.fail('Initialization error lost')
        self.assertEqual(spy.close_calls,1)
    def test_failed_commit_not_replaced_by_cleanup(self):
        primary=RuntimeError('commit');spy=self.spy(rollback_error=KeyboardInterrupt('rollback'),close_error=OSError('close'));spy.commit=Mock(side_effect=primary)
        with patch.object(database,'get_conn',return_value=spy):
            try:database.save_all_signal(signal())
            except BaseException as caught:self.assertIs(caught,primary)
            else:self.fail('Commit error lost')
        self.assertEqual(spy.rollback_calls,1);self.assertEqual(spy.close_calls,1)
        with database._owned_connection() as conn:self.assertEqual(conn.execute('SELECT COUNT(*) FROM all_signals').fetchone()[0],0)
