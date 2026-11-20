"""Bounded JSON IO error precedence and missing-state consumer safety."""
import json
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import runtime_utils as runtime
from risk_manager import RiskManager, RiskConfig
from fib_fvg_tracker import _load

class BrokenNotesError(OSError):
    def add_note(self, text):
        raise KeyboardInterrupt('secondary diagnostic')

class FileSpy:
    def __init__(self, real, read_error=None, close_error=None):
        self.real=real; self.read_error=read_error; self.close_error=close_error; self.close_calls=0
    def __enter__(self): return self
    def __exit__(self, *args): self.close()
    def read(self, *args):
        if self.read_error is not None: raise self.read_error
        return self.real.read(*args)
    def close(self):
        self.close_calls+=1
        self.real.close()
        if self.close_error is not None: raise self.close_error

class JsonReadOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'state.json'; self.path.write_bytes(b'{"value":1}')
        self.spies=[]
    @contextmanager
    def fault(self, read_error=None, close_error=None):
        original=Path.open
        def opened(path, *args, **kwargs):
            real=original(path,*args,**kwargs)
            if path==self.path and args and args[0]=='rb':
                spy=FileSpy(real,read_error,close_error); self.spies.append(spy); return spy
            return real
        with patch.object(Path,'open',opened): yield
    def assert_closed(self):
        self.assertTrue(self.spies)
        for spy in self.spies:
            self.assertEqual(spy.close_calls,1); self.assertTrue(spy.real.closed)
    def assert_post_open(self, read=None, close=None):
        primary=read if read is not None else close
        with self.fault(read,close):
            with self.assertRaises(OSError) as caught: runtime.strict_json_read(self.path)
        self.assertNotIsInstance(caught.exception,FileNotFoundError)
        self.assertIs(caught.exception.__cause__,primary); self.assert_closed()
    def test_open_absence_keeps_original_exception(self):
        original=FileNotFoundError('open missing')
        with patch.object(Path,'open',side_effect=original):
            with self.assertRaises(FileNotFoundError) as caught: runtime.strict_json_read(self.path)
        self.assertIs(caught.exception,original)
    def test_missing_read_is_not_missing_source(self): self.assert_post_open(read=FileNotFoundError('read missing'))
    def test_missing_close_is_not_missing_source(self): self.assert_post_open(close=FileNotFoundError('close missing'))
    def test_missing_read_remains_cause_after_close_fault(self):
        self.assert_post_open(read=FileNotFoundError('read missing'),close=KeyboardInterrupt('close'))
    def test_read_oserror_precedes_missing_close(self):
        primary=OSError('read failure')
        with self.fault(primary,FileNotFoundError('close missing')):
            with self.assertRaises(OSError) as caught: runtime.strict_json_read(self.path)
        self.assertIs(caught.exception,primary); self.assert_closed()
    def test_read_keyboard_interrupt_precedes_close_failure(self):
        primary=KeyboardInterrupt('read interrupted')
        with self.fault(primary,OSError('close failed')):
            with self.assertRaises(KeyboardInterrupt) as caught: runtime.strict_json_read(self.path)
        self.assertIs(caught.exception,primary); self.assert_closed()
    def test_read_system_exit_precedes_close_failure(self):
        primary=SystemExit(9)
        with self.fault(primary,FileNotFoundError('close missing')):
            with self.assertRaises(SystemExit) as caught: runtime.strict_json_read(self.path)
        self.assertIs(caught.exception,primary); self.assert_closed()
    def test_broken_diagnostic_cannot_replace_read_error(self):
        primary=BrokenNotesError('read failure')
        with self.fault(primary,OSError('close failure')):
            with self.assertRaises(BrokenNotesError) as caught: runtime.strict_json_read(self.path)
        self.assertIs(caught.exception,primary); self.assert_closed()
    def test_successful_read_still_rejects_ordinary_close_failure(self):
        primary=OSError('close failure')
        with self.fault(close_error=primary):
            with self.assertRaises(OSError) as caught: runtime.strict_json_read(self.path)
        self.assertIs(caught.exception,primary); self.assert_closed()
    def test_successful_read_still_propagates_close_interruption(self):
        primary=KeyboardInterrupt('close interruption')
        with self.fault(close_error=primary):
            with self.assertRaises(KeyboardInterrupt) as caught: runtime.strict_json_read(self.path)
        self.assertIs(caught.exception,primary); self.assert_closed()
    def test_valid_read_closes_once(self):
        with self.fault(): self.assertEqual(runtime.strict_json_read(self.path),{'value':1})
        self.assert_closed()
    def test_array_opt_out_preserved(self):
        self.path.write_bytes(b'[1,2]')
        self.assertEqual(runtime.strict_json_read(self.path,require_object=False),[1,2])
        with self.assertRaises(ValueError): runtime.strict_json_read(self.path)
    def test_exact_byte_limit_and_oversize(self):
        self.assertEqual(runtime.strict_json_read(self.path,max_bytes=11),{'value':1})
        with self.assertRaises(ValueError): runtime.strict_json_read(self.path,max_bytes=10)
    def test_invalid_limits_rejected_before_open(self):
        for limit in [True,False,0,-1,1.2,'20',None]:
            with self.subTest(limit=limit),patch.object(Path,'open') as opened:
                with self.assertRaises(ValueError): runtime.strict_json_read(self.path,max_bytes=limit)
                opened.assert_not_called()
    def test_invalid_utf8_closed_before_decode(self):
        self.path.write_bytes(b'\xff')
        with self.fault():
            with self.assertRaises(UnicodeDecodeError): runtime.strict_json_read(self.path)
        self.assert_closed()
    def test_unsafe_json_remains_rejected(self):
        for data in [b'{"x":NaN}',b'{"x":Infinity}',b'{"x":1,"x":2}',b'{"x":1e-999}',b'{"x":1e999}',b'{']:
            with self.subTest(data=data):
                self.path.write_bytes(data)
                with self.assertRaises(ValueError): runtime.strict_json_read(self.path)
    def anchor(self):
        self.path.write_text(json.dumps({'day':datetime.now(timezone.utc).date().isoformat(),'day_start_equity':10000.}))
        return self.path.read_bytes()
    def build(self,manager,equity=9000.):
        pattern=SimpleNamespace(signal='BUY',_grade='A',entry=100.,stop_loss=99.,take_profit=103.,rr=3.)
        spec={'trade_tick_size':1.,'trade_tick_value_loss':1.,'volume_min':.01,'volume_max':100.,'volume_step':.01}
        return manager.build_plan(pattern,symbol='BTCUSD',equity=equity,spread=0.,symbol_spec=spec)
    def test_fresh_risk_manager_read_fault_does_not_reset_anchor(self):
        before=self.anchor()
        with self.fault(read_error=FileNotFoundError('read missing')):
            manager=RiskManager(RiskConfig(),self.path); plan=self.build(manager)
        self.assertFalse(plan.approved); self.assertIsNotNone(manager._state_error)
        self.assertEqual(self.path.read_bytes(),before); self.assert_closed()
    def test_fresh_risk_manager_close_fault_does_not_reset_anchor(self):
        before=self.anchor()
        with self.fault(close_error=FileNotFoundError('close missing')):
            manager=RiskManager(RiskConfig(),self.path); plan=self.build(manager)
        self.assertFalse(plan.approved); self.assertIsNotNone(manager._state_error)
        self.assertEqual(self.path.read_bytes(),before); self.assert_closed()
    def test_risk_read_error_not_hidden_by_missing_close(self):
        before=self.anchor()
        with self.fault(OSError('read failure'),FileNotFoundError('close missing')):
            manager=RiskManager(RiskConfig(),self.path); plan=self.build(manager)
        self.assertFalse(plan.approved); self.assertEqual(self.path.read_bytes(),before); self.assert_closed()
    def test_known_risk_anchor_retained_through_fault_and_recovery(self):
        before=self.anchor(); manager=RiskManager(RiskConfig(),self.path)
        with self.fault(read_error=FileNotFoundError('read missing')): self.assertFalse(self.build(manager).approved)
        self.assertEqual(manager._day_start_equity,10000.)
        self.assertFalse(self.build(manager).approved)
        self.assertIsNone(manager._state_error); self.assertEqual(self.path.read_bytes(),before)
        self.assert_closed()
    def test_genuinely_absent_fresh_risk_state_initializes(self):
        self.path.unlink(); manager=RiskManager(RiskConfig(),self.path)
        self.assertTrue(self.build(manager).approved)
        self.assertEqual(json.loads(self.path.read_text())['day_start_equity'],9000.)
    def test_fvg_missing_read_does_not_default(self):
        self.path.write_text('{"zones":{},"event_history":[]}')
        with self.fault(read_error=FileNotFoundError('read missing')):
            with self.assertRaises(OSError): _load(self.path,{'fallback':True})
        self.assert_closed()
    def test_fvg_missing_close_does_not_default(self):
        self.path.write_text('{"zones":{},"event_history":[]}')
        with self.fault(close_error=FileNotFoundError('close missing')):
            with self.assertRaises(OSError): _load(self.path,{'fallback':True})
        self.assert_closed()
    def test_fvg_genuine_absence_preserves_default_identity(self):
        self.path.unlink(); default={'zones':{},'event_history':[]}
        self.assertIs(_load(self.path,default),default)

if __name__=='__main__': unittest.main()
