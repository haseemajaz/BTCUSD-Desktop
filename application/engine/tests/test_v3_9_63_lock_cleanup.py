"""Real file ownership, mocked backends, and primary lock-error precedence."""
import unittest,tempfile,os,sys
from pathlib import Path
from types import SimpleNamespace as NS
from contextlib import ExitStack
from unittest.mock import patch
import runtime_utils as rt

class BrokenNotesError(RuntimeError):
    def add_note(self,text):raise KeyboardInterrupt('note')
class OperationAbort(BaseException):pass
class LockHandle:
    def __init__(self,real,phase=None,error=None,close_error=None):
        self.real=real;self.phase=phase;self.error=error;self.close_error=close_error;self.close_calls=0;self.seek_calls=0
    def __enter__(self):return self
    def __exit__(self,*args):self.close()
    def fileno(self):return self.real.fileno()
    def seek(self,offset):
        self.seek_calls+=1
        if (self.phase=='initial_seek' and self.seek_calls==1) or (self.phase=='release_seek' and self.seek_calls==2):raise self.error
        return self.real.seek(offset)
    def write(self,value):
        if self.phase=='seed_write':raise self.error
        return self.real.write(value)
    def flush(self):
        if self.phase=='seed_flush':raise self.error
        return self.real.flush()
    def close(self):
        self.close_calls+=1;self.real.close()
        if self.close_error:raise self.close_error

class LockCleanupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def exercise(self,*,body_error=None,acquire_error=None,release_error=None,close_error=None,phase=None,phase_error=None,expected=None,backends=('posix','nt')):
        for backend in backends:
            with self.subTest(backend=backend):
                path=self.root/(backend+'.state');lock=Path(str(path)+'.lock');real=lock.open('a+b');self.addCleanup(real.close)
                handle=LockHandle(real,phase,phase_error,close_error);calls=[];entered=[]
                def native(fd,mode,*length):
                    calls.append((mode,length,real.tell()))
                    if mode==1 and acquire_error:raise acquire_error
                    if mode==2 and release_error:raise release_error
                fake=NS(LK_LOCK=1,LK_UNLCK=2,locking=native,LOCK_EX=1,LOCK_UN=2,flock=native)
                def stat(fd):
                    if phase=='stat':raise phase_error
                    return os.fstat(fd)
                with ExitStack() as stack:
                    stack.enter_context(patch.object(Path,'open',return_value=handle));stack.enter_context(patch.object(rt,'os',NS(name=backend,fstat=stat)))
                    stack.enter_context(patch.dict(sys.modules,{'msvcrt' if backend=='nt' else 'fcntl':fake}))
                    try:
                        with rt.process_file_lock(path):
                            entered.append(True)
                            if body_error:raise body_error
                    except BaseException as caught:
                        if expected is None:raise
                        self.assertIs(caught,expected)
                    else:self.assertIsNone(expected,'Expected lock failure')
                self.assertEqual(handle.close_calls,1);self.assertTrue(real.closed)
                if acquire_error or phase in ('initial_seek','seed_write','seed_flush','stat'):
                    self.assertEqual(entered,[]);self.assertFalse(any(c[0]==2 for c in calls))
                else:self.assertEqual(entered,[True])
                self.assertTrue(lock.exists())
                if backend=='nt':self.assertTrue(all(c[1]==(1,) and c[2]==0 for c in calls))
    def test_body_error_not_replaced_by_unlock_error(self):
        e=RuntimeError('body');self.exercise(body_error=e,release_error=OSError('unlock'),expected=e)
    def test_body_interrupt_not_replaced_by_unlock_exit(self):
        e=KeyboardInterrupt('body');self.exercise(body_error=e,release_error=SystemExit(9),expected=e)
    def test_body_exit_not_replaced_by_close_error(self):
        e=SystemExit(8);self.exercise(body_error=e,close_error=OSError('close'),expected=e)
    def test_body_error_not_replaced_by_close_interrupt(self):
        e=RuntimeError('body');self.exercise(body_error=e,close_error=KeyboardInterrupt('close'),expected=e)
    def test_failed_notes_preserve_body_error(self):
        e=BrokenNotesError('body');self.exercise(body_error=e,release_error=OSError('unlock'),close_error=OSError('close'),expected=e)
    def test_unlock_error_primary_when_body_succeeded(self):
        e=OSError('unlock');self.exercise(release_error=e,close_error=OSError('close'),expected=e)
    def test_unlock_interrupt_primary_when_body_succeeded(self):
        e=KeyboardInterrupt('unlock');self.exercise(release_error=e,close_error=SystemExit(9),expected=e)
    def test_acquisition_error_not_replaced_by_close_error(self):
        e=OSError('acquire');self.exercise(acquire_error=e,close_error=OSError('close'),expected=e)
    def test_acquisition_interrupt_not_replaced_by_close_exit(self):
        e=KeyboardInterrupt('acquire');self.exercise(acquire_error=e,close_error=SystemExit(9),expected=e)
    def test_acquisition_failure_never_enters_or_unlocks(self):
        e=OSError('acquire');self.exercise(acquire_error=e,expected=e)
    def test_close_failure_without_primary_propagates(self):
        e=OSError('close');self.exercise(close_error=e,expected=e)
    def test_close_interrupt_without_primary_propagates(self):
        e=KeyboardInterrupt('close');self.exercise(close_error=e,expected=e)
    def test_unlock_failure_without_primary_propagates(self):
        e=OSError('unlock');self.exercise(release_error=e,expected=e)
    def test_unlock_cleanup_note_when_supported(self):
        e=RuntimeError('body');self.exercise(body_error=e,release_error=OSError('unlock'),expected=e)
        self.assertTrue(any('unlock' in n and 'OSError' in n for n in e.__notes__))
    def test_close_cleanup_note_when_supported(self):
        e=RuntimeError('body');self.exercise(body_error=e,close_error=OSError('close'),expected=e)
        self.assertTrue(any('close' in n and 'OSError' in n for n in e.__notes__))
    def test_body_error_identity_without_cleanup_faults(self):
        e=RuntimeError('body');self.exercise(body_error=e,expected=e)
    def test_mock_windows_release_seek_does_not_mask_body(self):
        e=RuntimeError('body');self.exercise(body_error=e,phase='release_seek',phase_error=OSError('seek'),expected=e,backends=('nt',))
    def test_mock_windows_release_seek_failure_propagates(self):
        e=OSError('seek');self.exercise(phase='release_seek',phase_error=e,expected=e,backends=('nt',))
    def test_mock_windows_initial_seek_error_preserved(self):
        e=OSError('seek');self.exercise(phase='initial_seek',phase_error=e,close_error=OSError('close'),expected=e,backends=('nt',))
    def test_mock_windows_seed_write_error_preserved(self):
        e=OSError('write');self.exercise(phase='seed_write',phase_error=e,close_error=OSError('close'),expected=e,backends=('nt',))
    def test_mock_windows_seed_flush_error_preserved(self):
        e=OSError('flush');self.exercise(phase='seed_flush',phase_error=e,close_error=OSError('close'),expected=e,backends=('nt',))
    def test_mock_windows_stat_error_preserved(self):
        e=OSError('stat');self.exercise(phase='stat',phase_error=e,close_error=OSError('close'),expected=e,backends=('nt',))
    def test_custom_baseexception_not_masked(self):
        e=OperationAbort('body');self.exercise(body_error=e,release_error=OSError('unlock'),close_error=OSError('close'),expected=e)
    def test_failed_note_preserves_unlock_primary(self):
        e=BrokenNotesError('unlock');self.exercise(release_error=e,close_error=OSError('close'),expected=e)
    def test_native_posix_reacquisition_and_stable_lock_file(self):
        if os.name!='posix':self.skipTest('Native POSIX check only')
        path=self.root/'native';lock=Path(str(path)+'.lock')
        with rt.process_file_lock(path):before=lock.stat().st_ino
        with self.assertRaises(ValueError):
            with rt.process_file_lock(path):raise ValueError('body')
        with rt.process_file_lock(path):self.assertEqual(lock.stat().st_ino,before)
        self.assertTrue(lock.exists())
    def test_mock_windows_seed_and_byte_range_preserved(self):
        self.exercise(backends=('nt',));self.assertEqual((self.root/'nt.state.lock').read_bytes(),b'\0')
