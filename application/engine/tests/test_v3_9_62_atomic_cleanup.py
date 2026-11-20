"""Fault-injected atomic publication ownership and error precedence."""
import unittest,tempfile,os,errno,json,math,io
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch
import runtime_utils as rt
import database

class BrokenNotesError(RuntimeError):
    def add_note(self,note):raise KeyboardInterrupt('note failed')
class HandleSpy:
    def __init__(self,real,phase=None,error=None,close_error=None):
        self.real=real;self.phase=phase;self.error=error;self.close_error=close_error;self.close_calls=0
    def __enter__(self):return self
    def __exit__(self,*args):self.close()
    def write(self,text):
        if self.phase=='write':raise self.error
        return self.real.write(text)
    def flush(self):
        if self.phase=='flush':raise self.error
        return self.real.flush()
    def fileno(self):return self.real.fileno()
    def close(self):
        self.close_calls+=1;self.real.close()
        if self.close_error:raise self.close_error

class AtomicCleanupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.writers=((rt.atomic_json_write,{'x':1}),(rt.atomic_text_write,'new\n'),(database._atomic_json,{'x':1}))
    def run_fault(self,phase,primary,*,close_error=None,unlink_error=None,raw_close_error=None,expect_clean=True):
        for i,(writer,payload) in enumerate(self.writers):
            with self.subTest(writer=writer.__name__):
                folder=self.root/str(i);folder.mkdir(exist_ok=True);dest=folder/'result';dest.write_bytes(b'old');fds=[];handles=[];owned=[]
                orig_make=rt.tempfile.mkstemp;orig_open=rt.os.fdopen;orig_close=rt.os.close
                def make(*args,**kwargs):
                    fd,path=orig_make(*args,**kwargs);fds.append(fd);stat=os.fstat(fd);owned.append((fd,stat.st_dev,stat.st_ino));return fd,path
                def open_file(fd,*args,**kwargs):
                    if phase=='fdopen':raise primary
                    handle=HandleSpy(orig_open(fd,*args,**kwargs),phase,primary,primary if phase=='close' else close_error);handles.append(handle);return handle
                def raw_close(fd):
                    orig_close(fd)
                    if raw_close_error:raise raw_close_error
                # Real cleanup of any raw descriptors left by the original implementation.
                def emergency_close():
                    for fd,device,inode in owned:
                        try:
                            stat=os.fstat(fd)
                            if (stat.st_dev,stat.st_ino)==(device,inode):orig_close(fd)
                        except OSError:pass
                self.addCleanup(emergency_close)
                with ExitStack() as stack:
                    stack.enter_context(patch.object(rt.tempfile,'mkstemp',side_effect=make));stack.enter_context(patch.object(rt.os,'fdopen',side_effect=open_file))
                    if raw_close_error:stack.enter_context(patch.object(rt.os,'close',side_effect=raw_close))
                    if phase=='fsync':stack.enter_context(patch.object(rt.os,'fsync',side_effect=primary))
                    if phase=='replace':stack.enter_context(patch.object(rt.os,'replace',side_effect=primary))
                    if unlink_error:stack.enter_context(patch.object(rt.os,'unlink',side_effect=unlink_error))
                    try:writer(dest,payload)
                    except BaseException as caught:self.assertIs(caught,primary)
                    else:self.fail('Expected publication failure')
                self.assertEqual(dest.read_bytes(),b'old')
                for fd in fds:
                    with self.assertRaises(OSError) as caught:os.fstat(fd)
                    self.assertEqual(caught.exception.errno,errno.EBADF)
                if expect_clean:self.assertEqual(list(folder.glob('*.tmp')),[])
                for handle in handles:self.assertTrue(handle.real.closed)
    def test_fdopen_failure_releases_descriptor(self):self.run_fault('fdopen',OSError('fdopen'))
    def test_fdopen_interrupt_releases_descriptor_and_temp(self):self.run_fault('fdopen',KeyboardInterrupt('fdopen'))
    def test_write_interrupt_removes_temp(self):self.run_fault('write',KeyboardInterrupt('write'))
    def test_flush_system_exit_removes_temp(self):self.run_fault('flush',SystemExit(9))
    def test_fsync_interrupt_removes_temp(self):self.run_fault('fsync',KeyboardInterrupt('fsync'))
    def test_replace_interrupt_removes_temp(self):self.run_fault('replace',KeyboardInterrupt('replace'))
    def test_write_error_not_replaced_by_close_error(self):self.run_fault('write',RuntimeError('write'),close_error=OSError('close'))
    def test_write_error_not_replaced_by_close_interrupt(self):self.run_fault('write',RuntimeError('write'),close_error=KeyboardInterrupt('close'))
    def test_primary_not_replaced_by_unlink_interrupt(self):self.run_fault('fsync',RuntimeError('fsync'),unlink_error=KeyboardInterrupt('unlink'),expect_clean=False)
    def test_primary_not_replaced_by_unlink_runtime_error(self):self.run_fault('fsync',RuntimeError('fsync'),unlink_error=RuntimeError('unlink'),expect_clean=False)
    def test_raw_close_interrupt_not_replacing_open_error(self):self.run_fault('fdopen',RuntimeError('fdopen'),raw_close_error=KeyboardInterrupt('close'))
    def test_note_failure_preserves_primary(self):self.run_fault('write',BrokenNotesError('write'),close_error=OSError('close'))
    def test_close_failure_never_reports_success(self):self.run_fault('close',OSError('close'))
    def test_ordinary_failure_cleanup_unchanged(self):self.run_fault('fsync',OSError('fsync'))
    def test_cleanup_failures_noted_when_supported(self):
        primary=RuntimeError('write');self.run_fault('write',primary,close_error=OSError('close'))
        self.assertTrue(any('close' in n and 'OSError' in n for n in primary.__notes__))
    def test_unlink_oserror_noted_not_hidden(self):
        primary=RuntimeError('fsync');self.run_fault('fsync',primary,unlink_error=OSError('unlink'),expect_clean=False)
        self.assertTrue(any('unlink' in n and 'OSError' in n for n in primary.__notes__))
    def test_successful_json_bytes_and_text_newlines_unchanged(self):
        for i,(writer,payload) in enumerate(self.writers):
            dest=self.root/str(i);writer(dest,payload)
            expected=json.dumps(payload,indent=2,default=str,allow_nan=False).encode() if isinstance(payload,dict) else payload.encode()
            self.assertEqual(dest.read_bytes(),expected);self.assertEqual(list(self.root.glob('*.tmp')),[])
    def test_failed_create_does_not_change_destination(self):
        for writer,payload in self.writers:
            dest=self.root/'result';dest.write_bytes(b'old');primary=OSError('create')
            with patch.object(rt.tempfile,'mkstemp',side_effect=primary):
                try:writer(dest,payload)
                except OSError as caught:self.assertIs(caught,primary)
                else:self.fail('Expected create failure')
            self.assertEqual(dest.read_bytes(),b'old')
    def test_strict_json_and_text_validation_before_creation(self):
        with patch.object(rt.tempfile,'mkstemp',side_effect=AssertionError('opened early')):
            with self.assertRaises(ValueError):rt.atomic_json_write(self.root/'packet',{'bad':math.nan})
            with self.assertRaises(ValueError):rt.atomic_json_write(self.root/'packet',{1:'a','1':'b'})
            with self.assertRaises(TypeError):rt.atomic_text_write(self.root/'packet',None)
    def test_post_replace_interrupt_does_not_claim_rollback(self):
        for i,(writer,payload) in enumerate(self.writers):
            dest=self.root/str(i);dest.write_bytes(b'old');original=rt.os.replace;primary=KeyboardInterrupt('after commit')
            def replaced(source,target):original(source,target);raise primary
            with patch.object(rt.os,'replace',side_effect=replaced):
                try:writer(dest,payload)
                except BaseException as caught:self.assertIs(caught,primary)
                else:self.fail('Expected interruption')
            self.assertNotEqual(dest.read_bytes(),b'old');self.assertEqual(list(self.root.glob('*.tmp')),[])
