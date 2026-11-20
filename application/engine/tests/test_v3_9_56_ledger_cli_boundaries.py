"""Ledger inspection CLI ownership, bounded queries and strict output."""
import io
import json
import math
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import Mock,patch
import ledger_cli as cli
from trade_ledger import TradeLedger
from runtime_utils import strict_json_loads

class LedgerCliBoundaryTests(unittest.TestCase):
    def fake(self):
        ledger=Mock();ledger.summary.return_value={'completed':0,'total_r':0.0};ledger.open_trades.return_value=[];ledger.db.execute.return_value=[];return ledger
    def invoke(self,ledger,command='summary',extra=(),out=None):
        out=io.StringIO() if out is None else out
        with patch.object(cli,'TradeLedger',return_value=ledger),patch.object(sys,'argv',['ledger_cli',command,*extra]),patch.object(sys,'stdout',out):cli.main()
        return out.getvalue()
    def query_failure(self,command):
        ledger=self.fake();primary=RuntimeError('query failure')
        if command=='summary':ledger.summary.side_effect=primary
        elif command=='open':ledger.open_trades.side_effect=primary
        else:ledger.db.execute.side_effect=primary
        with self.assertRaises(RuntimeError) as caught:self.invoke(ledger,command)
        self.assertIs(caught.exception,primary);ledger.close.assert_called_once()
    def test_summary_failure_closes(self):self.query_failure('summary')
    def test_open_failure_closes(self):self.query_failure('open')
    def test_candle_query_failure_closes(self):self.query_failure('recent-candles')
    def test_matches_query_failure_closes(self):self.query_failure('matches')
    def test_query_interrupt_closes(self):
        ledger=self.fake();ledger.summary.side_effect=KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):self.invoke(ledger)
        ledger.close.assert_called_once()
    def test_iteration_failure_closes(self):
        def rows():yield {'entry':100};raise sqlite3.OperationalError('cursor failure')
        ledger=self.fake();ledger.db.execute.return_value=rows()
        with self.assertRaises(sqlite3.OperationalError):self.invoke(ledger,'recent-candles')
        ledger.close.assert_called_once()
    def invalid_number(self,command,value):
        ledger=self.fake();out=io.StringIO()
        if command=='summary':ledger.summary.return_value={'value':value}
        elif command=='open':ledger.open_trades.return_value=[{'value':value}]
        else:ledger.db.execute.return_value=[{'value':value}]
        with self.assertRaises(ValueError):self.invoke(ledger,command,out=out)
        self.assertEqual(out.getvalue(),'');ledger.close.assert_called_once()
    def test_summary_nonfinite_output_rejects(self):
        for x in (math.inf,-math.inf,math.nan):self.invalid_number('summary',x)
    def test_open_nonfinite_output_rejects(self):
        for x in (math.inf,-math.inf,math.nan):self.invalid_number('open',x)
    def test_candle_nonfinite_output_rejects(self):
        for x in (math.inf,-math.inf,math.nan):self.invalid_number('recent-candles',x)
    def test_matches_nonfinite_output_rejects(self):
        for x in (math.inf,-math.inf,math.nan):self.invalid_number('matches',x)
    def test_integer_outside_shared_reader_range_rejects(self):self.invalid_number('recent-candles',10**400)
    def test_duplicate_encoded_keys_reject_before_output(self):
        ledger=self.fake();ledger.summary.return_value={1:'numeric','1':'text'};out=io.StringIO()
        with self.assertRaises(ValueError):self.invoke(ledger,out=out)
        self.assertEqual(out.getvalue(),'');ledger.close.assert_called_once()
    def test_string_coercion_failure_closes(self):
        class Broken:
            def __str__(self):raise OSError('cannot serialize')
        ledger=self.fake();ledger.summary.return_value={'value':Broken()}
        with self.assertRaises(OSError):self.invoke(ledger)
        ledger.close.assert_called_once()
    def test_primary_query_error_survives_close_failure(self):
        ledger=self.fake();primary=RuntimeError('query');ledger.summary.side_effect=primary;ledger.close.side_effect=OSError('close')
        with self.assertRaises(RuntimeError) as caught:self.invoke(ledger)
        self.assertIs(caught.exception,primary);self.assertTrue(any('OSError' in x for x in getattr(primary, "__notes__", ())))
    def test_close_interrupt_does_not_mask_query_error(self):
        ledger=self.fake();primary=RuntimeError('query');ledger.summary.side_effect=primary;ledger.close.side_effect=KeyboardInterrupt()
        with self.assertRaises(RuntimeError) as caught:self.invoke(ledger)
        self.assertIs(caught.exception,primary);self.assertTrue(any('KeyboardInterrupt' in x for x in getattr(primary, "__notes__", ())))
    def test_unavailable_notes_do_not_mask_query_error(self):
        class Primary(RuntimeError):
            def add_note(self,n):raise TypeError('no notes')
        ledger=self.fake();primary=Primary('query');ledger.summary.side_effect=primary;ledger.close.side_effect=OSError('close')
        with self.assertRaises(Primary) as caught:self.invoke(ledger)
        self.assertIs(caught.exception,primary)
    def test_success_close_failure_has_no_success_payload(self):
        ledger=self.fake();ledger.close.side_effect=OSError('close');out=io.StringIO()
        with self.assertRaises(OSError):self.invoke(ledger,out=out)
        self.assertEqual(out.getvalue(),'')
    def test_broken_stdout_happens_after_close(self):
        ledger=self.fake()
        with patch('builtins.print',side_effect=BrokenPipeError('stdout')),self.assertRaises(BrokenPipeError):self.invoke(ledger)
        ledger.close.assert_called_once()
    def test_output_interrupt_happens_after_close(self):
        ledger=self.fake()
        with patch('builtins.print',side_effect=KeyboardInterrupt()),self.assertRaises(KeyboardInterrupt):self.invoke(ledger)
        ledger.close.assert_called_once()
    def test_constructor_error_preserved_without_output(self):
        primary=RuntimeError('constructor');out=io.StringIO()
        with patch.object(cli,'TradeLedger',side_effect=primary),patch.object(sys,'argv',['ledger_cli','summary']),patch.object(sys,'stdout',out),self.assertRaises(RuntimeError) as caught:cli.main()
        self.assertIs(caught.exception,primary);self.assertEqual(out.getvalue(),'')
    def rejected_limit(self,value):
        with patch.object(cli,'TradeLedger') as factory,patch.object(sys,'argv',['ledger_cli','recent-candles','--limit',value]),patch.object(sys,'stderr',io.StringIO()),self.assertRaises(SystemExit) as caught:cli.main()
        self.assertEqual(caught.exception.code,2);factory.assert_not_called()
    def test_negative_limit_rejects_before_database_open(self):self.rejected_limit('-1')
    def test_zero_limit_rejects_before_database_open(self):self.rejected_limit('0')
    def test_over_limit_rejects_before_database_open(self):self.rejected_limit('1001')
    def test_huge_limit_rejects_before_database_open(self):self.rejected_limit(str(10**100))
    def test_fractional_limit_rejects_before_database_open(self):self.rejected_limit('1.5')
    def test_noninteger_limit_rejects_before_database_open(self):self.rejected_limit('not-a-number')
    def test_limit_endpoints_bind_without_interpolation(self):
        for command in ('recent-candles','matches'):
            for n in (1,1000):
                ledger=self.fake();self.invoke(ledger,command,['--limit',str(n)])
                self.assertEqual(ledger.db.execute.call_args.args[1],(n,));self.assertIn('LIMIT ?',ledger.db.execute.call_args.args[0])
    def test_default_limit_twenty_retained(self):
        ledger=self.fake();self.invoke(ledger,'matches');self.assertEqual(ledger.db.execute.call_args.args[1],(20,))
    def test_all_commands_close_once_on_success(self):
        for command in ('summary','open','recent-candles','matches'):
            ledger=self.fake();strict_json_loads(self.invoke(ledger,command),require_object=False);ledger.close.assert_called_once()
    def test_valid_zero_and_subnormal_output_preserved(self):
        ledger=self.fake();ledger.summary.return_value={'zero':0.0,'tiny':5e-324}
        self.assertEqual(strict_json_loads(self.invoke(ledger)),ledger.summary.return_value)
    def test_datetime_and_literal_nonfinite_strings_preserved(self):
        ledger=self.fake();now=datetime(2026,1,1,tzinfo=timezone.utc);ledger.summary.return_value={'time':now,'note':'Infinity','context_json':'{"value":NaN}'}
        data=strict_json_loads(self.invoke(ledger));self.assertEqual(data['time'],str(now));self.assertEqual(data['note'],'Infinity');self.assertEqual(data['context_json'],'{"value":NaN}')
    def test_close_precedes_output(self):
        ledger=self.fake();out=io.StringIO();ledger.close.side_effect=lambda:self.assertEqual(out.getvalue(),'')
        data=self.invoke(ledger,out=out);self.assertTrue(data);ledger.close.assert_called_once()
    def test_open_listing_not_silently_truncated_by_unused_limit(self):
        ledger=self.fake();ledger.open_trades.return_value=[{'id':i} for i in range(3)]
        self.assertEqual(len(strict_json_loads(self.invoke(ledger,'open',['--limit','1']),require_object=False)),3)

class RealLedgerCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'ledger.db';self.owner=TradeLedger(self.path);self.addCleanup(self.owner.close);self.readers=[]
    def reader(self,path):
        obj=TradeLedger(path);self.addCleanup(obj.db.close);self.readers.append(obj);return obj
    def run_cli(self,command):
        out=io.StringIO()
        with patch.object(cli,'TradeLedger',side_effect=self.reader),patch.object(sys,'argv',['ledger_cli',command,'--db',str(self.path)]),patch.object(sys,'stdout',out):cli.main()
        return out.getvalue()
    def assert_reader_closed(self):
        with self.assertRaises(sqlite3.ProgrammingError):self.readers[-1].db.execute('SELECT 1')
    def test_empty_real_database_summary_and_commands(self):
        for command in ('summary','open','recent-candles','matches'):
            data=strict_json_loads(self.run_cli(command),require_object=False);self.assert_reader_closed()
            self.assertEqual(data['candles'],0) if command=='summary' else self.assertEqual(data,[])
    def test_real_infinite_candle_rejects_without_repair(self):
        with self.owner.db:self.owner.db.execute("INSERT INTO candles(symbol,timeframe,open_time,close_time,open,recorded_utc) VALUES ('BTCUSD','M15','2025-01-01T00:00:00Z','2025-01-01T00:15:00Z',?,'2025-01-01T00:15:00Z')",(math.inf,))
        with self.assertRaises(ValueError):self.run_cli('recent-candles')
        self.assert_reader_closed();self.assertTrue(math.isinf(self.owner.db.execute('SELECT open FROM candles').fetchone()[0]))
    def test_real_query_failure_closes_without_success_output(self):
        with self.owner.db:self.owner.db.execute('DROP TABLE candle_logic')
        # Force the CLI read connection to an already-open owner whose table is
        # deliberately missing, avoiding TradeLedger's normal schema creation.
        reader=TradeLedger(self.path);self.addCleanup(reader.db.close)
        with reader.db:reader.db.execute('DROP TABLE candle_logic')
        out=io.StringIO()
        with patch.object(cli,'TradeLedger',return_value=reader),patch.object(sys,'argv',['ledger_cli','matches']),patch.object(sys,'stdout',out),self.assertRaises(sqlite3.OperationalError):cli.main()
        self.assertEqual(out.getvalue(),'')
        with self.assertRaises(sqlite3.ProgrammingError):reader.db.execute('SELECT 1')

if __name__=='__main__':unittest.main()
