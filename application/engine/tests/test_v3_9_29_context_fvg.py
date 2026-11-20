import io
import json
import tempfile
import unittest
from datetime import datetime, timezone, tzinfo
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pandas as pd
from bitcoin_native import BitcoinContextFeed, _f
from options_context import OptionsContextFeed, _number
from fib_fvg_research import backtest_fvg_timeframe
from data_manager import read_ohlc_csv
import fib_fvg_research_cli as cli

NOW=datetime(2026,1,1,1,tzinfo=timezone.utc)
class NoOffset(tzinfo):
    def utcoffset(self,dt): return None

def bars():
    n=120
    df=pd.DataFrame({'Open':105.,'High':107.,'Low':103.,'Close':105.,'Volume':1000.},index=pd.date_range('2026-01-01',periods=n,freq='1h',tz='UTC'))
    df.iloc[28]=[98,100,96,99,1100];df.iloc[29]=[101,111,100,110,2200];df.iloc[30]=[112,114,110,113,1800]
    return df

class ContextTests(unittest.TestCase):
    feeds=((BitcoinContextFeed,'funding_rate_8h'),(OptionsContextFeed,'atm_iv_30d_pct'))
    def latest(self, cls,text,now=NOW):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'ctx';p.write_text(text,encoding='utf-8');return cls(p).latest(now)
    def test_boolean_age_rejected(self):
        for cls,_ in self.feeds:
            with self.subTest(cls=cls),self.assertRaises(ValueError): cls('unused',True)
    def test_string_age_rejected(self):
        for cls,_ in self.feeds:
            with self.subTest(cls=cls),self.assertRaises(ValueError): cls('unused','6')
    def test_underflow_age_rejected(self):
        for cls,_ in self.feeds:
            with self.subTest(cls=cls),self.assertRaises(ValueError): cls('unused',1e-300)
    def test_overflow_age_typed_error(self):
        for cls,_ in self.feeds:
            with self.subTest(cls=cls),self.assertRaises(ValueError): cls('unused',1e308)
    def test_false_aware_cutoff_rejected(self):
        for cls,_ in self.feeds:
            with self.subTest(cls=cls),self.assertRaises(ValueError): cls('unused').latest(NOW.replace(tzinfo=NoOffset()))
    def test_duplicate_headers_rejected(self):
        for cls,metric in self.feeds:
            with self.subTest(cls=cls),self.assertRaises(ValueError): self.latest(cls,f'time_utc,{metric},{metric}\n2026-01-01T00:00:00Z,1,2\n')
    def test_missing_time_header_rejected_even_empty(self):
        for cls,metric in self.feeds:
            with self.subTest(cls=cls),self.assertRaises(ValueError): self.latest(cls,metric+'\n')
    def test_short_row_rejected(self):
        for cls,metric in self.feeds:
            with self.subTest(cls=cls),self.assertRaises(ValueError): self.latest(cls,f'time_utc,{metric},source\n2026-01-01T00:00:00Z,1\n')
    def test_long_row_rejected(self):
        for cls,metric in self.feeds:
            with self.subTest(cls=cls),self.assertRaises(ValueError): self.latest(cls,f'time_utc,{metric}\n2026-01-01T00:00:00Z,1,extra\n')
    def test_bom_supported(self):
        for cls,metric in self.feeds:
            with self.subTest(cls=cls): self.assertEqual(getattr(self.latest(cls,f'\ufefftime_utc,{metric}\n2026-01-01T00:00:00Z,1\n'),metric),1)
    def test_conflicting_latest_instant_rejected(self):
        for cls,metric in self.feeds:
            with self.subTest(cls=cls),self.assertRaises(ValueError): self.latest(cls,f'time_utc,{metric}\n2026-01-01T00:00:00Z,1\n2026-01-01T05:00:00+05:00,2\n')
    def test_identical_latest_duplicates_supported(self):
        for cls,metric in self.feeds:
            with self.subTest(cls=cls): self.assertEqual(getattr(self.latest(cls,f'time_utc,{metric}\n2026-01-01T00:00:00Z,1\n2026-01-01T05:00:00+05:00,1\n'),metric),1)
    def test_partial_gap_cannot_publish_one_bound(self):
        c=self.latest(BitcoinContextFeed,'time_utc,cme_gap_low\n2026-01-01T00:00:00Z,-1\n')
        self.assertIsNone(c.cme_gap_low);self.assertIsNone(c.cme_gap_high)
    def test_numeric_helper_overflow_neutral(self):
        for f in (_f,_number):
            with self.subTest(f=f):self.assertIsNone(f(10**400))
    def test_numeric_helper_boolean_neutral(self):
        for f in (_f,_number):
            with self.subTest(f=f):self.assertIsNone(f(True))
    def test_bad_latest_number_not_backfilled(self):
        for cls,metric in self.feeds:
            with self.subTest(cls=cls): self.assertIsNone(getattr(self.latest(cls,f'time_utc,{metric}\n2025-12-31T23:00:00Z,1\n2026-01-01T00:00:00Z,nan\n'),metric))
    def test_future_conflicts_do_not_change_past_selection(self):
        for cls,metric in self.feeds:
            with self.subTest(cls=cls): self.assertEqual(getattr(self.latest(cls,f'time_utc,{metric}\n2026-01-01T00:00:00Z,1\n2026-01-02T00:00:00Z,2\n2026-01-02T00:00:00Z,3\n'),metric),1)

    def test_optional_missing_and_header_only_remain_unavailable(self):
        for cls,metric in self.feeds:
            with self.subTest(cls=cls):
                self.assertIsNone(self.latest(cls,'time_utc,'+metric+'\n'))
                with tempfile.TemporaryDirectory() as td:self.assertIsNone(cls(Path(td)/'missing').latest(NOW))
    def test_naive_rows_are_not_reinterpreted_as_utc(self):
        for cls,metric in self.feeds:
            with self.subTest(cls=cls):self.assertIsNone(self.latest(cls,f'time_utc,{metric}\n2026-01-01T00:00:00,1\n'))
    def test_valid_complete_cme_gap_retained(self):
        c=self.latest(BitcoinContextFeed,'time_utc,cme_gap_low,cme_gap_high\n2026-01-01T00:00:00Z,100,110\n')
        self.assertEqual((c.cme_gap_low,c.cme_gap_high),(100,110))
    def test_older_conflict_does_not_replace_latest(self):
        for cls,metric in self.feeds:
            with self.subTest(cls=cls):self.assertEqual(getattr(self.latest(cls,f'time_utc,{metric}\n2025-12-31T23:00:00Z,1\n2025-12-31T23:00:00Z,2\n2026-01-01T00:00:00Z,3\n'),metric),3)

class FVGTests(unittest.TestCase):
    def report(self,df=None,**kw): return backtest_fvg_timeframe(bars() if df is None else df,'H1',**kw)
    def test_unrepresentable_counts_rejected(self):
        for field in ('horizon','min_samples'):
            with self.subTest(field=field),self.assertRaises(ValueError):self.report(**{field:10**400})
    def test_boolean_horizon_rejected(self):
        with self.assertRaises(ValueError):self.report(horizon=True)
    def test_zero_horizon_rejected(self):
        with self.assertRaises(ValueError):self.report(horizon=0)
    def test_boolean_min_samples_rejected(self):
        with self.assertRaises(ValueError):self.report(min_samples=True)
    def test_negative_min_samples_rejected(self):
        with self.assertRaises(ValueError):self.report(min_samples=-1)
    def test_bad_timeframe_rejected_before_short_history(self):
        with self.assertRaises(ValueError):backtest_fvg_timeframe(bars().iloc[:1],'BAD')
    def test_naive_index_rejected(self):
        df=bars();df.index=df.index.tz_localize(None)
        with self.assertRaises(ValueError):self.report(df)
    def test_reversed_history_rejected(self):
        with self.assertRaises(ValueError):self.report(bars().iloc[::-1])
    def test_duplicate_index_rejected(self):
        df=bars();df.index=pd.DatetimeIndex([df.index[0],*df.index[:-1]])
        with self.assertRaises(ValueError):self.report(df)
    def test_missing_interval_rejected(self):
        with self.assertRaises(ValueError):self.report(bars().drop(bars().index[5]))
    def test_impossible_ohlc_rejected(self):
        df=bars();df.iloc[4,df.columns.get_loc('High')]=1
        with self.assertRaises(ValueError):self.report(df)
    def test_nonfinite_ohlc_rejected(self):
        df=bars();df.iloc[4,df.columns.get_loc('Close')]=np.nan
        with self.assertRaises(ValueError):self.report(df)
    def test_negative_volume_rejected(self):
        df=bars();df.iloc[4,df.columns.get_loc('Volume')]=-1
        with self.assertRaises(ValueError):self.report(df)
    def test_invalid_volume_rejected(self):
        df=bars();df.iloc[4,df.columns.get_loc('Volume')]=np.inf
        with self.assertRaises(ValueError):self.report(df)
    def test_numeric_string_prices_rejected_for_direct_frame(self):
        df=bars().astype(object);df.iloc[4,0]='105'
        with self.assertRaises(ValueError):self.report(df)
    def target_trade(self,df):return next(t for t in self.report(df,horizon=10,min_samples=1)['trades'] if t['formed']==str(df.index[30]))
    def test_entry_bar_target_order_not_assumed(self):
        df=bars();df.iloc[31:41]=[112,114,110,113,1000]
        df.iloc[31]=[120,130,104,112,1000]
        trade=self.target_trade(df)
        self.assertNotEqual(trade['outcome'],'WIN')
    def test_subsequent_stop_gap_records_more_than_one_r(self):
        df=bars();df.iloc[31]=[106,107,104,106,1000];df.iloc[32]=[90,95,88,91,1000]
        trade=self.target_trade(df)
        self.assertEqual(trade['outcome'],'LOSS');self.assertLess(trade['r'],-1)

    def test_research_levels_retain_full_precision(self):
        df=bars()*0.00001
        trade=self.target_trade(df)
        self.assertGreater(trade['entry'],0)
        self.assertLess(trade['stop'],trade['entry']);self.assertGreater(trade['target'],trade['entry'])
    def test_last_complete_formation_window_is_not_dropped(self):
        df=bars();df.iloc[107]=[98,100,96,99,1100];df.iloc[108]=[101,111,100,110,2200];df.iloc[109]=[112,114,110,113,1800]
        self.assertTrue(any(t['formed']==str(df.index[109]) for t in self.report(df,horizon=10)['trades']))
    def test_session_classification_is_utc_not_display_timezone(self):
        utc=bars();local=utc.copy();local.index=local.index.tz_convert('Asia/Karachi')
        a=self.report(utc,horizon=10)['trades'];b=self.report(local,horizon=10)['trades']
        self.assertEqual([t.get('session') for t in a],[t.get('session') for t in b])
    def test_valid_short_frame_reports_insufficient(self):
        self.assertEqual(self.report(bars().iloc[:10])['status'],'INSUFFICIENT_DATA')
    def test_zero_volume_preserves_valid_research(self):
        df=bars();df['Volume']=0
        self.assertIn(self.report(df)['status'],{'INSUFFICIENT_SAMPLE','RESEARCH_READY'})
    def test_entry_bar_stop_first_preserved(self):
        df=bars();df.iloc[31]=[106,130,90,106,1000]
        t=self.target_trade(df);self.assertEqual(t['outcome'],'LOSS');self.assertEqual(t['r'],-1)
    def test_later_target_is_credited(self):
        df=bars();df.iloc[31]=[106,107,104,106,1000];df.iloc[32]=[112,130,105,120,1000]
        t=self.target_trade(df);self.assertEqual(t['outcome'],'WIN');self.assertEqual(t['r'],2)
    def test_later_favorable_gap_is_capped_at_target(self):
        df=bars();df.iloc[31]=[106,107,104,106,1000];df.iloc[32]=[140,145,135,142,1000]
        t=self.target_trade(df);self.assertEqual(t['r'],2);self.assertEqual(t['exit_price'],t['target'])
    def test_sell_stop_gap_records_adverse_open(self):
        df=bars();df.iloc[28]=[112,114,110,113,1000];df.iloc[29]=[109,110,98,99,2200];df.iloc[30]=[98,100,96,99,1000]
        df.iloc[31]=[106,107,104,106,1000];df.iloc[32]=[130,135,128,132,1000]
        t=self.target_trade(df);self.assertEqual(t['direction'],'SELL');self.assertLess(t['r'],-1);self.assertEqual(t['exit_price'],130)

class CsvCliTests(unittest.TestCase):
    def write(self,td,df=None):
        p=Path(td)/'bars.csv';(bars() if df is None else df).to_csv(p,index_label='timestamp');return p
    def test_cli_valid_output_is_strict_and_disclosed(self):
        with tempfile.TemporaryDirectory() as td:
            p=self.write(td);out=Path(td)/'out'
            with patch('sys.argv',['cli',str(p),'--output',str(out)]),patch('sys.stdout',new=io.StringIO()):cli.main()
            d=json.loads(out.read_text());self.assertIn('no spread',d['cost_model']);self.assertEqual(d['entry_bar_target_policy'],'DEFER_UNPROVEN_TARGET')
    def test_cli_nonfinite_report_preserves_old_output(self):
        with tempfile.TemporaryDirectory() as td:
            p=self.write(td);out=Path(td)/'out';out.write_text('old')
            with patch('sys.argv',['cli',str(p),'--output',str(out)]),patch.object(cli,'backtest_fvg_timeframe',return_value={'metric':float('nan')}),self.assertRaises(ValueError):cli.main()
            self.assertEqual(out.read_text(),'old')
    def test_shared_csv_rejects_ambiguous_time_aliases(self):
        with tempfile.TemporaryDirectory() as td:
            p=self.write(td);text=p.read_text().replace('timestamp,','timestamp,time,',1).splitlines();p.write_text(text[0]+'\n'+'\n'.join(l.split(',')[0]+','+l for l in text[1:]))
            with self.assertRaises(ValueError):read_ohlc_csv(p)
    def test_shared_csv_rejects_short_row(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'bad';p.write_text('time,open,high,low,close\n2026-01-01T00:00:00Z,100,101,99\n')
            with self.assertRaises(ValueError):read_ohlc_csv(p)
    def test_shared_csv_supports_timestamp_alias(self):
        with tempfile.TemporaryDirectory() as td:self.assertEqual(len(read_ohlc_csv(self.write(td))),120)
    def test_cli_rejects_naive_timestamps(self):
        with tempfile.TemporaryDirectory() as td:
            df=bars();df.index=df.index.tz_localize(None);p=self.write(td,df);out=Path(td)/'out';out.write_text('old')
            with patch('sys.argv',['cli',str(p),'--output',str(out)]),self.assertRaises(ValueError):cli.main()
            self.assertEqual(out.read_text(),'old')
    def test_cli_failure_preserves_existing_report(self):
        with tempfile.TemporaryDirectory() as td:
            p=self.write(td);out=Path(td)/'out';out.write_text('old')
            with patch('sys.argv',['cli',str(p),'--output',str(out)]),patch('runtime_utils.os.replace',side_effect=OSError('disk failed')),self.assertRaises(OSError):cli.main()
            self.assertEqual(out.read_text(),'old')
    def test_shared_csv_rejects_extra_row_fields(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'bad';p.write_text('time,open,high,low,close\n2026-01-01T00:00:00Z,100,101,99,100,extra\n')
            with self.assertRaises(ValueError):read_ohlc_csv(p)
