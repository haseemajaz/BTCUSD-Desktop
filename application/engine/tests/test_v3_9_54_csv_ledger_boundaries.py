"""Historical wire fidelity and failed-ledger ownership regressions."""
import csv
import io
import json
import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,Mock
import pandas as pd
import numpy as np
from data_manager import _parse_ohlc_csv,read_ohlc_csv,write_snapshot,load_snapshot,inspect_quality,assert_usable
from trade_ledger import TradeLedger
from event_backtester import EventBacktester
from test_v3_9_48_research_numeric_inputs import config,pattern


def text(column='Spread',value='0',note='ok',count=6):
    return f'time,Open,High,Low,Close,Volume,{column},Note\n'+''.join(
        f'2025-01-01T00:{i*15:02d}:00Z,100,101,99,100,10,{value},{note}\n' if i<4 else
        f'2025-01-01T01:{(i-4)*15:02d}:00Z,100,101,99,100,10,{value},{note}\n' for i in range(count))


class CsvBoundaryTests(unittest.TestCase):
    def rejects(self,content):
        with self.assertRaises(ValueError): _parse_ohlc_csv(content)
    def test_positive_spread_underflow(self): self.rejects(text(value='1e-400'))
    def test_negative_spread_underflow(self): self.rejects(text(value='-1e-400'))
    def test_arbitrary_spread_column_underflow(self): self.rejects(text(column='SpreadPx',value='1e-400'))
    def test_volume_underflow(self): self.rejects(text().replace(',10,0,ok',',1e-400,0,ok'))
    def test_open_underflow(self): self.rejects(text().replace(',100,101,99,100,',',1e-400,101,99,100,'))
    def test_high_underflow(self): self.rejects(text().replace(',100,101,99,100,',',100,1e-400,99,100,'))
    def test_low_underflow(self): self.rejects(text().replace(',100,101,99,100,',',100,101,1e-400,100,'))
    def test_close_underflow(self): self.rejects(text().replace(',100,101,99,100,',',100,101,99,1e-400,'))
    def test_post_quote_junk(self): self.rejects(text(note='"annotation"junk'))
    def test_unclosed_quote(self): self.rejects(text(note='"unterminated',count=1))
    def test_malformed_header_quote(self): self.rejects(text().replace('Note\n','"Note"junk\n',1))
    def test_late_row_underflow_rejects_entire_file(self):
        content=text();lines=content.splitlines();lines[-1]=lines[-1].replace(',10,0,ok',',10,1e-400,ok');self.rejects('\n'.join(lines)+'\n')
    def test_explicit_zeros_remain_supported(self):
        for token in ('0','-0.0','0e-400','+0.00'):
            df=_parse_ohlc_csv(text(value=token));self.assertTrue((df.Spread==0).all())
    def test_supported_subnormal_preserved(self):
        df=_parse_ohlc_csv(text(value='5e-324'));self.assertTrue((df.Spread==5e-324).all())
    def test_ordinary_nonzero_supported(self):
        df=_parse_ohlc_csv(text(value='0.125'));self.assertTrue((df.Spread==.125).all());assert_usable(inspect_quality(df,'M15'))
    def test_quoted_multiline_comma_escape_supported(self):
        content=text(note='"a, b\n""quoted"""');df=_parse_ohlc_csv(content)
        self.assertEqual(len(df),6);self.assertEqual(df.Note.iloc[0],'a, b\n"quoted"')
    def test_blank_lines_do_not_shift_token_binding(self):
        content=text().replace('\n','\n\n');df=_parse_ohlc_csv(content);self.assertEqual(len(df),6)
    def test_mixed_text_annotation_not_coerced(self):
        lines=text().splitlines();lines[1]=lines[1].replace(',ok',',1e-400');df=_parse_ohlc_csv('\n'.join(lines)+'\n')
        self.assertEqual(df.Note.iloc[0],'1e-400');self.assertEqual(df.Note.iloc[1],'ok')
    def test_boolean_extra_column_not_numeric_zero_evidence(self):
        df=_parse_ohlc_csv(text(note='False'));self.assertFalse(bool(df.Note.iloc[0]))
    def test_bom_read_and_bytes_preserved(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'bars.csv';payload=('\ufeff'+text()).encode('utf-8');p.write_bytes(payload)
            self.assertEqual(len(read_ohlc_csv(p)),6);self.assertEqual(p.read_bytes(),payload)
    def test_rejected_input_bytes_preserved(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'bars.csv';payload=text(value='1e-400').encode();p.write_bytes(payload)
            with self.assertRaises(ValueError):read_ohlc_csv(p)
            self.assertEqual(p.read_bytes(),payload)
    def test_dynamic_spread_underflow_rejects_before_detector(self):
        detector=Mock(return_value=[pattern()])
        with self.assertRaises(ValueError):
            EventBacktester(config(spread_column='SpreadPx')).run(_parse_ohlc_csv(text(column='SpreadPx',value='1e-400')),detector)
        detector.assert_not_called()
    def test_valid_dynamic_spread_still_runs(self):
        trades=EventBacktester(config(spread_column='SpreadPx')).run(_parse_ohlc_csv(text(column='SpreadPx',value='0')),lambda _:[pattern()])
        self.assertTrue(trades);self.assertEqual(trades[0].spread_entry,0)
    def snapshot_underflow(self,verify):
        with tempfile.TemporaryDirectory() as td:
            df=_parse_ohlc_csv(text());write_snapshot(df,'M15',td)
            p=Path(td)/'M15.csv';content=p.read_text().replace(',10,0,ok',',10,1e-400,ok');self.assertIn('1e-400',content);p.write_text(content)
            m=Path(td)/'M15.manifest.json';manifest=json.loads(m.read_text());manifest['sha256']=hashlib.sha256(p.read_bytes()).hexdigest();m.write_text(json.dumps(manifest))
            with self.assertRaises(ValueError):load_snapshot(td,'M15',verify=verify)
    def test_matching_hash_snapshot_underflow_rejects(self): self.snapshot_underflow(True)
    def test_hash_optout_snapshot_underflow_rejects(self): self.snapshot_underflow(False)


class ConnectionSpy:
    def __init__(self,real,fail=None,close_error=False):
        self.real=real;self.fail=fail;self.close_error=close_error;self.closed=False
    @property
    def row_factory(self):return self.real.row_factory
    @row_factory.setter
    def row_factory(self,value):
        if self.fail=='row_factory':raise RuntimeError('injected row_factory')
        self.real.row_factory=value
    def execute(self,sql,*args):
        if self.fail=='pragma' and sql.startswith('PRAGMA busy_timeout'):raise RuntimeError('injected pragma')
        return self.real.execute(sql,*args)
    def executescript(self,sql):
        if self.fail=='schema':raise RuntimeError('injected schema')
        return self.real.executescript(sql)
    def __enter__(self):
        if self.fail=='enter':raise RuntimeError('injected enter')
        self.real.__enter__();return self
    def __exit__(self,*args):
        result=self.real.__exit__(*args)
        if self.fail=='exit':raise RuntimeError('injected exit')
        return result
    def close(self):
        self.closed=True;self.real.close()
        if self.close_error:raise OSError('injected cleanup')

class LedgerConstructionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'ledger.db'
    def fail_phase(self,phase):
        real=sqlite3.connect(self.path);self.addCleanup(real.close);spy=ConnectionSpy(real,phase)
        with patch('trade_ledger.sqlite3.connect',return_value=spy),self.assertRaises(RuntimeError):TradeLedger(self.path)
        self.assertTrue(spy.closed)
        with self.assertRaises(sqlite3.ProgrammingError):real.execute('SELECT 1')
    def test_row_factory_failure_closes(self):self.fail_phase('row_factory')
    def test_pragma_failure_closes(self):self.fail_phase('pragma')
    def test_schema_failure_closes(self):self.fail_phase('schema')
    def test_context_entry_failure_closes(self):self.fail_phase('enter')
    def test_context_exit_failure_closes(self):self.fail_phase('exit')
    def test_migration_failure_closes_real_connection(self):
        real=sqlite3.connect(self.path);self.addCleanup(real.close)
        with patch('trade_ledger.sqlite3.connect',return_value=real),patch.object(TradeLedger,'_migrate',side_effect=RuntimeError('migration')),self.assertRaises(RuntimeError):TradeLedger(self.path)
        with self.assertRaises(sqlite3.ProgrammingError):real.execute('SELECT 1')
    def test_interrupt_initialization_closes(self):
        real=sqlite3.connect(self.path);self.addCleanup(real.close);spy=ConnectionSpy(real)
        with patch('trade_ledger.sqlite3.connect',return_value=spy),patch.object(TradeLedger,'_migrate',side_effect=KeyboardInterrupt()),self.assertRaises(KeyboardInterrupt):TradeLedger(self.path)
        self.assertTrue(spy.closed)
    def test_cleanup_failure_preserves_primary_error(self):
        real=sqlite3.connect(self.path);self.addCleanup(real.close);spy=ConnectionSpy(real,close_error=True);primary=RuntimeError('migration')
        with patch('trade_ledger.sqlite3.connect',return_value=spy),patch.object(TradeLedger,'_migrate',side_effect=primary),self.assertRaises(RuntimeError) as raised:TradeLedger(self.path)
        self.assertIs(raised.exception,primary);self.assertTrue(spy.closed);self.assertTrue(any('OSError' in note for note in primary.__notes__))
    def test_unavailable_exception_notes_do_not_mask_primary(self):
        class PrimaryError(RuntimeError):
            def add_note(self,note):raise TypeError('no notes')
        real=sqlite3.connect(self.path);self.addCleanup(real.close);spy=ConnectionSpy(real,close_error=True);primary=PrimaryError('migration')
        with patch('trade_ledger.sqlite3.connect',return_value=spy),patch.object(TradeLedger,'_migrate',side_effect=primary),self.assertRaises(PrimaryError) as raised:TradeLedger(self.path)
        self.assertIs(raised.exception,primary);self.assertTrue(spy.closed)
    def test_success_keeps_caller_owned_connection_open(self):
        ledger=TradeLedger(self.path);self.addCleanup(ledger.close);self.assertEqual(ledger.db.execute('SELECT 1').fetchone()[0],1)
    def test_failed_constructor_allows_clean_reopen(self):
        with patch.object(TradeLedger,'_migrate',side_effect=RuntimeError('migration')),self.assertRaises(RuntimeError):TradeLedger(self.path)
        ledger=TradeLedger(self.path);self.addCleanup(ledger.close);self.assertIsNotNone(ledger.db.execute("SELECT name FROM sqlite_master WHERE name='trades'").fetchone())

if __name__=='__main__':unittest.main()
