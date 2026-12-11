"""Snapshot publication preflight and partial scanner construction ownership."""
import ast
import io
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stdout,redirect_stderr
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import pandas as pd
import data_manager as dm
from bitcoin_native import BitcoinContextFeed
from options_context import OptionsContextFeed
from trade_ledger import TradeLedger
from runtime_utils import resolve_project_path


def frame(zone='UTC'):
    return pd.DataFrame({'Open':[100.]*4,'High':[101.]*4,'Low':[99.]*4,'Close':[100.]*4,'Volume':[10.]*4},index=pd.date_range('2025-01-01',periods=4,freq='15min',tz=zone))

class SnapshotPublicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'snapshots'
        dm.write_snapshot(frame(),'M15',self.root)
    def before(self):return {p.name:p.read_bytes() for p in self.root.iterdir()}
    def invalid_column(self,name,value='annotation'):
        df=frame();df[name]=value;saved=self.before();before=df.copy(deep=True)
        with self.assertRaises(ValueError):dm.write_snapshot(df,'M15',self.root)
        self.assertEqual(self.before(),saved);pd.testing.assert_frame_equal(before,df)
        self.assertEqual(len(dm.load_snapshot(self.root,'M15')),4)
    def test_time_collision_preserves_old_pair(self):self.invalid_column('time')
    def test_datetime_alias_preserves_old_pair(self):self.invalid_column('datetime')
    def test_date_alias_preserves_old_pair(self):self.invalid_column('date')
    def test_timestamp_alias_preserves_old_pair(self):self.invalid_column('timestamp')
    def test_casefold_time_collision_preserves_old_pair(self):self.invalid_column(' TIME ')
    def test_empty_column_preserves_old_pair(self):self.invalid_column('')
    def test_whitespace_column_preserves_old_pair(self):self.invalid_column('   ')
    def test_spread_underflow_preserves_old_pair(self):self.invalid_column('Spread','1e-400')
    def test_custom_spread_underflow_preserves_old_pair(self):self.invalid_column('SpreadPx','-1e-400')
    def test_numerically_inferred_metadata_underflow_rejects(self):self.invalid_column('OtherNumeric','1e-400')
    def test_invalid_new_destination_not_created(self):
        df=frame();df['time']='annotation';dest=Path(self.tmp.name)/'new'/ 'snapshots'
        with self.assertRaises(ValueError):dm.write_snapshot(df,'M15',dest)
        self.assertFalse(dest.parent.exists())
    def test_reader_preflight_failure_preserves_pair(self):
        saved=self.before()
        with patch.object(dm,'_parse_ohlc_csv',side_effect=ValueError('preflight')),self.assertRaises(ValueError):dm.write_snapshot(frame(),'M15',self.root)
        self.assertEqual(self.before(),saved)
    def test_preflight_interrupt_preserves_pair(self):
        saved=self.before()
        with patch.object(dm,'_parse_ohlc_csv',side_effect=KeyboardInterrupt()),self.assertRaises(KeyboardInterrupt):dm.write_snapshot(frame(),'M15',self.root)
        self.assertEqual(self.before(),saved)
    def test_represented_quality_mismatch_preserves_pair(self):
        saved=self.before()
        with patch.object(dm,'_assert_snapshot_quality',side_effect=ValueError('quality')),self.assertRaises(ValueError):dm.write_snapshot(frame(),'M15',self.root)
        self.assertEqual(self.before(),saved)
    def test_valid_offset_frame_remains_supported(self):
        manifest=dm.write_snapshot(frame('Asia/Karachi'),'M15',self.root)
        loaded=dm.load_snapshot(self.root,'M15');self.assertEqual(loaded.index[0],frame('Asia/Karachi').index[0]);self.assertEqual(manifest['quality']['timezone'],'Asia/Karachi')
    def test_supported_subnormal_spread_roundtrip(self):
        df=frame();df['SpreadPx']=5e-324;dm.write_snapshot(df,'M15',self.root)
        self.assertTrue((dm.load_snapshot(self.root,'M15').SpreadPx==5e-324).all())
    def test_valid_multiline_annotation_roundtrip(self):
        df=frame();df['Note']='line1, comma\n"line2"';dm.write_snapshot(df,'M15',self.root)
        self.assertEqual(dm.load_snapshot(self.root,'M15').Note.iloc[0],df.Note.iloc[0])
    def test_supported_numeric_text_inference_unchanged(self):
        df=frame();df['SpreadPx']='0.125';dm.write_snapshot(df,'M15',self.root)
        self.assertTrue((dm.load_snapshot(self.root,'M15').SpreadPx==.125).all())
    def test_mixed_text_underflow_annotation_remains_text(self):
        df=frame();df['Note']=['1e-400','annotation','annotation','annotation'];dm.write_snapshot(df,'M15',self.root)
        self.assertEqual(dm.load_snapshot(self.root,'M15').Note.iloc[0],'1e-400')
    def test_valid_source_frame_not_mutated(self):
        df=frame();saved=df.copy(deep=True);dm.write_snapshot(df,'M15',self.root);pd.testing.assert_frame_equal(df,saved)


class SignalDouble:
    SIGINT=2;SIGTERM=15
    def __init__(self):
        self.prior={2:object(),15:object()};self.handlers=dict(self.prior);self.calls=[];self.fail_calls=set()
    def signal(self,signum,handler):
        self.calls.append((signum,handler))
        if len(self.calls) in self.fail_calls:raise RuntimeError('injected signal registration')
        previous=self.handlers[signum];self.handlers[signum]=handler;return previous

class ScannerConstructionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.ledgers=[]
        source=Path(__file__).resolve().parents[1]/'scanner.py';tree=ast.parse(source.read_text())
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='BTCUSDScanner')
        defaults=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='DEFAULT_CONFIG' for t in n.targets)))
        self.feed=NS(disconnect=Mock());self.public=NS(stop=Mock());self.signals=SignalDouble()
        names='AlertDeduplicator WebhookAlerter GUIDashboard SignalFilter RiskConfig RiskManager AuditLogger RegimeRouter TradeChecker DriftMonitor PortfolioRiskConfig PortfolioRiskGuard HealthMonitor'.split()
        self.env={name:Mock() for name in names}
        self.env.update(DEFAULT_CONFIG=defaults,resolve_project_path=resolve_project_path,MT5Feed=Mock(return_value=self.feed),NewsGate=NS(from_csv=Mock()),TradeLedger=self.make_ledger,BitcoinContextFeed=BitcoinContextFeed,OptionsContextFeed=OptionsContextFeed,PublicDataHub=Mock(return_value=self.public),sys=sys,signal=self.signals)
        exec(compile(ast.Module(body=[cls],type_ignores=[]),str(source),'exec'),self.env)
        self.cls=self.env['BTCUSDScanner'];self.config={'ledger_path':str(Path(self.tmp.name)/'ledger.db'),'dashboard':False}
    def make_ledger(self,path):
        obj=TradeLedger(path);self.addCleanup(obj.db.close);obj.close=Mock(wraps=obj.close);self.ledgers.append(obj);return obj
    def failed(self,changes=None,error=ValueError):
        with self.assertRaises(error) as caught:self.cls({**self.config,**(changes or {})})
        return caught.exception
    def assert_closed(self):
        self.assertTrue(self.ledgers)
        for ledger in self.ledgers:
            with self.assertRaises(sqlite3.ProgrammingError):ledger.db.execute('SELECT 1')
            ledger.close.assert_called_once()
    def test_bad_crypto_age_releases_acquired_ledger(self):
        self.failed({'crypto_context_max_age_hours':0});self.assert_closed();self.feed.disconnect.assert_called_once()
    def test_bad_options_age_releases_acquired_ledger(self):
        self.failed({'options_context_max_age_hours':0});self.assert_closed()
    def test_public_constructor_failure_closes_ledger(self):
        self.env['PublicDataHub'].side_effect=RuntimeError('public constructor');self.failed(error=RuntimeError);self.assert_closed()
    def test_health_failure_stops_acquired_public_service(self):
        self.env['HealthMonitor'].side_effect=RuntimeError('health');self.failed(error=RuntimeError);self.assert_closed();self.public.stop.assert_called_once()
    def test_early_error_skips_unacquired_resources(self):
        self.env['AlertDeduplicator'].side_effect=RuntimeError('early');self.failed(error=RuntimeError)
        self.assertEqual(self.ledgers,[]);self.feed.disconnect.assert_called_once();self.public.stop.assert_not_called()
    def test_ledger_factory_error_still_releases_feed(self):
        self.env['TradeLedger']=Mock(side_effect=RuntimeError('ledger factory'));self.failed(error=RuntimeError)
        self.feed.disconnect.assert_called_once();self.assertEqual(self.ledgers,[])
    def test_initialization_interrupt_preserved_and_releases_ledger(self):
        self.env['HealthMonitor'].side_effect=KeyboardInterrupt();self.failed(error=KeyboardInterrupt);self.assert_closed();self.public.stop.assert_called_once()
    def test_feed_cleanup_failure_does_not_skip_ledger(self):
        self.feed.disconnect.side_effect=OSError('disconnect');error=self.failed({'crypto_context_max_age_hours':0});self.assert_closed()
        self.assertTrue(any('feed' in n and 'OSError' in n for n in error.__notes__))
    def test_public_cleanup_interrupt_does_not_skip_ledger(self):
        self.public.stop.side_effect=KeyboardInterrupt();self.env['HealthMonitor'].side_effect=RuntimeError('health')
        error=self.failed(error=RuntimeError);self.assert_closed();self.assertTrue(any('KeyboardInterrupt' in n for n in error.__notes__))
    def test_second_signal_failure_restores_first_handler(self):
        self.signals.fail_calls={2};self.failed(error=RuntimeError);self.assert_closed();self.assertEqual(self.signals.handlers,self.signals.prior)
    def test_first_signal_failure_does_not_invent_restore(self):
        self.signals.fail_calls={1};self.failed(error=RuntimeError);self.assert_closed();self.assertEqual(len(self.signals.calls),1)
    def test_signal_restore_failure_does_not_skip_close(self):
        self.signals.fail_calls={2,3};error=self.failed(error=RuntimeError);self.assert_closed()
        self.assertTrue(any('signal rollback' in n for n in error.__notes__))
    def test_success_retains_owned_resources_until_cleanup(self):
        scanner=self.cls(self.config);self.assertEqual(self.ledgers[0].db.execute('SELECT 1').fetchone()[0],1)
        self.feed.disconnect.assert_not_called();self.public.stop.assert_not_called()
        with redirect_stdout(io.StringIO()),redirect_stderr(io.StringIO()):self.assertEqual(scanner._cleanup(),0)
        self.assert_closed()
    def test_primary_error_without_notes_survives_cleanup_error(self):
        class Primary(RuntimeError):
            def add_note(self,n):raise TypeError('notes unavailable')
        primary=Primary('health');self.env['HealthMonitor'].side_effect=primary;self.public.stop.side_effect=OSError('stop')
        self.assertIs(self.failed(error=Primary),primary);self.assert_closed()
    def test_reentrant_initialization_rollback_is_idempotent(self):
        scanner=self.cls.__new__(self.cls);scanner.feed=self.feed;scanner.ledger=NS(close=Mock());primary=RuntimeError('init')
        scanner.public_data=NS(stop=Mock(side_effect=lambda:scanner._rollback_initialization(primary)))
        scanner._rollback_initialization(primary);scanner._rollback_initialization(primary)
        scanner.public_data.stop.assert_called_once();scanner.feed.disconnect.assert_called_once();scanner.ledger.close.assert_called_once()

if __name__=='__main__':unittest.main()
