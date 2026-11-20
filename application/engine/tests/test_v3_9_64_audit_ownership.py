"""Audit IO failures, incomplete appends and path-lock owner lifetimes."""
import unittest,tempfile,gc,weakref,os,json
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import audit_log as audit
from audit_log import AuditLogger

class BrokenNotesError(RuntimeError):
    def add_note(self,text):raise KeyboardInterrupt('note')
class FileSpy:
    def __init__(self,real,phase,primary,close_error=None):
        self.real=real;self.phase=phase;self.primary=primary;self.close_error=close_error;self.close_calls=0
    def __enter__(self):return self
    def __exit__(self,*args):self.close()
    def write(self,text):
        if self.phase=='write':raise self.primary
        if self.phase=='short':
            n=len(text)//2;self.real.write(text[:n]);return n
        if self.phase=='none':return None
        return self.real.write(text)
    def read(self,*args):
        if self.phase=='read':raise self.primary
        return self.real.read(*args)
    def seek(self,*args):
        if self.phase=='seek':raise self.primary
        return self.real.seek(*args)
    def flush(self):return self.real.flush()
    def fileno(self):return self.real.fileno()
    def close(self):
        self.close_calls+=1;self.real.close()
        if self.close_error:raise self.close_error

class AuditOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def logger(self,name='events'):return AuditLogger(self.root/name,rule_version='test-audit')
    def fault(self,mode,phase,primary,close_error=None,invoke='write'):
        logger=self.logger();base=logger.write('base',{});original=Path.open;spies=[]
        def opened(path,*args,**kwargs):
            handle=original(path,*args,**kwargs);requested=args[0] if args else kwargs.get('mode','r')
            if path==logger.path and requested==mode:
                spy=FileSpy(handle,phase,primary,close_error);spies.append(spy);return spy
            return handle
        with ExitStack() as stack:
            stack.enter_context(patch.object(Path,'open',new=opened))
            if phase=='fsync':stack.enter_context(patch.object(audit.os,'fsync',side_effect=primary))
            try:
                if invoke=='read':logger.load_verified()
                else:logger.write('candidate',{})
            except BaseException as caught:self.assertIs(caught,primary)
            else:self.fail('Audit failure was silently successful')
        self.assertEqual(logger._last_hash,base)
        self.assertTrue(spies);self.assertTrue(all(s.real.closed and s.close_calls==1 for s in spies));return logger
    def test_append_error_not_masked_by_close_error(self):self.fault('a','write',OSError('write'),OSError('close'))
    def test_append_interrupt_not_masked_by_close_error(self):self.fault('a','write',KeyboardInterrupt('write'),OSError('close'))
    def test_fsync_interrupt_not_masked_by_close_exit(self):self.fault('a','fsync',KeyboardInterrupt('fsync'),SystemExit(9))
    def test_read_error_not_masked_by_close_error(self):self.fault('r','read',OSError('read'),OSError('close'),invoke='read')
    def test_tail_seek_error_not_masked_by_close_error(self):self.fault('rb','seek',OSError('seek'),OSError('close'))
    def test_tail_read_error_not_masked_by_close_error(self):self.fault('rb','read',OSError('read'),OSError('close'))
    def test_failed_notes_do_not_mask_append_error(self):self.fault('a','write',BrokenNotesError('write'),OSError('close'))
    def test_close_error_without_primary_still_propagates(self):
        e=OSError('close');self.fault('a','normal',e,e)
    def test_read_close_error_without_primary_propagates(self):
        e=OSError('close');self.fault('r','normal',e,e,invoke='read')
    def test_short_append_rejects_and_does_not_reset_corrupt_history(self):
        e=OSError('not used');logger=self.logger();base=logger.write('base',{});original=Path.open;spies=[]
        def opened(path,*args,**kwargs):
            h=original(path,*args,**kwargs)
            if path==logger.path and args and args[0]=='a':
                spy=FileSpy(h,'short',e);spies.append(spy);return spy
            return h
        with patch.object(Path,'open',new=opened),patch.object(audit.os,'fsync') as sync,self.assertRaisesRegex(OSError,'Incomplete audit'):
            logger.write('candidate',{})
        sync.assert_not_called();self.assertEqual(logger._last_hash,base);before=logger.path.read_bytes()
        self.assertFalse(logger.verify_chain()['ok'])
        with self.assertRaises(ValueError):logger.write('later',{})
        self.assertEqual(logger.path.read_bytes(),before);self.assertTrue(all(s.real.closed for s in spies))
    def test_missing_write_count_cannot_publish_fabricated_head(self):
        logger=self.logger();base=logger.write('base',{});original=Path.open
        def opened(path,*args,**kwargs):
            h=original(path,*args,**kwargs)
            return FileSpy(h,'none',OSError('unused')) if path==logger.path and args and args[0]=='a' else h
        with patch.object(Path,'open',new=opened),self.assertRaisesRegex(OSError,'Incomplete audit'):logger.write('candidate',{})
        self.assertEqual(logger._last_hash,base);self.assertEqual(logger.verify_chain()['checked'],1)
    def test_fsync_error_can_leave_complete_record_no_fake_rollback(self):
        logger=self.logger();base=logger.write('base',{});primary=OSError('fsync')
        with patch.object(audit.os,'fsync',side_effect=primary),self.assertRaises(OSError):logger.write('uncertain',{})
        self.assertEqual(logger._last_hash,base);self.assertEqual(logger.verify_chain()['checked'],2)
        logger.write('later',{});self.assertEqual(logger.verify_chain()['checked'],3)
    def test_close_error_can_leave_complete_record_no_fake_rollback(self):
        e=OSError('close');logger=self.fault('a','normal',e,e);self.assertEqual(logger.verify_chain()['checked'],2)
        logger.write('later',{});self.assertEqual(logger.verify_chain()['checked'],3)
    def test_corrupt_tail_is_not_truncated_or_repaired(self):
        logger=self.logger();logger.write('base',{})
        with logger.path.open('ab') as f:f.write(b'{"broken":')
        before=logger.path.read_bytes();self.assertFalse(logger.verify_chain()['ok'])
        with self.assertRaises(ValueError):logger.write('later',{})
        with self.assertRaises(ValueError):logger.load_verified()
        self.assertEqual(logger.path.read_bytes(),before)
    def test_complete_legacy_without_newline_remains_supported(self):
        logger=self.logger();logger.path.write_text('{"legacy": true}')
        logger.write('new',{});result=logger.verify_chain();self.assertTrue(result['ok']);self.assertEqual(result['legacy'],1);self.assertEqual(result['checked'],1)
    def test_unicode_record_hash_and_load_roundtrip(self):
        logger=self.logger();key=logger.write('unicode',{'text':'پاکستان','values':[1,True,None]})
        rows=logger.load_verified();self.assertEqual(rows[0]['event_hash'],key);self.assertEqual(rows[0]['text'],'پاکستان')
    def missing_after_open(self,invoke='read',close_fault=False):
        owner=self.logger();owner.write('base',{});fresh=self.logger();before=fresh.path.read_bytes();original=Path.open;primary=FileNotFoundError('IO after open')
        def opened(path,*args,**kwargs):
            handle=original(path,*args,**kwargs);mode=args[0] if args else kwargs.get('mode','r')
            if path==fresh.path and mode=='r':return FileSpy(handle,'normal' if close_fault else 'read',primary,primary if close_fault else None)
            return handle
        with patch.object(Path,'open',new=opened),self.assertRaises(FileNotFoundError):
            if invoke=='write':fresh.write('later',{})
            else:fresh.load_verified()
        self.assertEqual(fresh.path.read_bytes(),before);self.assertIsNone(fresh._last_hash)
    def test_post_open_missing_read_is_not_empty_history(self):self.missing_after_open()
    def test_post_open_missing_close_is_not_empty_history(self):self.missing_after_open(close_fault=True)
    def test_post_open_missing_read_cannot_reset_new_writer_chain(self):self.missing_after_open(invoke='write')
    def test_genuinely_missing_file_remains_valid_empty_history(self):
        logger=self.logger();self.assertFalse(logger.path.exists());self.assertEqual(logger.load_verified(),[]);self.assertTrue(logger.verify_chain()['ok'])
    def test_unused_path_lock_is_not_retained_forever(self):
        logger=self.logger();key=str(logger.path.resolve());ref=weakref.ref(logger._lock);del logger;gc.collect()
        self.assertIsNone(ref());self.assertNotIn(key,AuditLogger._path_locks)
    def test_live_loggers_for_same_path_share_lock(self):
        first=self.logger();second=self.logger();self.assertIs(first._lock,second._lock)
    def test_remaining_owner_retains_shared_lock(self):
        first=self.logger();second=self.logger();ref=weakref.ref(first._lock);del first;gc.collect()
        third=self.logger();self.assertIs(second._lock,third._lock);self.assertIs(ref(),third._lock)
    def test_many_unused_paths_prune_but_live_owner_remains(self):
        live=self.logger('live');loggers=[self.logger(str(i)) for i in range(50)];keys=[str(x.path.resolve()) for x in loggers]
        del loggers;gc.collect();self.assertTrue(all(k not in AuditLogger._path_locks for k in keys));self.assertIn(str(live.path.resolve()),AuditLogger._path_locks)
    def test_concurrent_constructor_owners_share_lock(self):
        with ThreadPoolExecutor(max_workers=8) as pool:owners=list(pool.map(lambda _:self.logger(),range(24)))
        self.assertEqual(len({id(x._lock) for x in owners}),1)
