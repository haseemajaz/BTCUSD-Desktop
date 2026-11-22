"""Legacy resolver evidence chronology; temporary SQLite and controlled feeds."""
import inspect
import io
import math
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import pandas as pd
import database

NOW=datetime(2026,10,10,12,0,tzinfo=timezone.utc)
FIRE=pd.Timestamp(NOW)-pd.Timedelta(minutes=6)

def frame(**kwargs):
    index=kwargs.pop('index',pd.date_range(FIRE,periods=6,freq='min'))
    row={'Open':[100.]*len(index),'High':[100.5]*len(index),'Low':[99.5]*len(index),'Close':[100.]*len(index)}
    row.update(kwargs);return pd.DataFrame(row,index=index)

def quote(width=.2,**kwargs):
    row={'bid':100.,'ask':100.+width,'spread':width,'time':NOW};row.update(kwargs);return row

class LegacyResolutionTests(unittest.TestCase):
    def setUp(self):
        from test_v3_9_21_live_history import fresh_anchor
        fresh_anchor(self)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=patch.multiple(database,DB_PATH=Path(self.tmp.name)/'test.db',DATA_DIR=Path(self.tmp.name));p.start();self.addCleanup(p.stop)
        with redirect_stdout(io.StringIO()):database.init_db()
    def setup_trade(self,fired=FIRE,side='BUY',**kwargs):
        row=dict(name='legacy audit',direction=side,timeframe='M1',entry=100.,sl=99. if side=='BUY' else 101.,tp=102. if side=='BUY' else 98.,confidence=85.);row.update(kwargs)
        sid=database.save_setup(row);conn=database.get_conn()
        try:conn.execute('UPDATE setups SET fired_ts=?,fired_at=? WHERE id=?',(pd.Timestamp(fired).timestamp(),pd.Timestamp(fired).isoformat(),sid));conn.commit()
        finally:conn.close()
        return sid
    def row(self):
        conn=database.get_conn()
        try:return dict(conn.execute('SELECT * FROM setups ORDER BY id DESC LIMIT 1').fetchone())
        finally:conn.close()
    def tick(self,ts,price,bid,ask):
        conn=database.get_conn()
        try:conn.execute('INSERT INTO price_ticks (ts,price,bid,ask) VALUES (?,?,?,?)',(pd.Timestamp(ts).timestamp(),price,bid,ask));conn.commit()
        finally:conn.close()
    def run_resolver(self,bars=None,tick=None):
        feed=NS(get_ohlcv=lambda *a,**kw:bars,get_tick=lambda:quote() if tick is None else tick) if bars is not None else None
        if 'as_of' in inspect.signature(database.resolve_pending_via_ticks).parameters:return database.resolve_pending_via_ticks(feed,as_of=NOW)
        with patch.object(database.time,'time',return_value=NOW.timestamp()):return database.resolve_pending_via_ticks(feed)
    def test_pre_fire_execution_bar_extremes_cannot_resolve(self):
        self.setup_trade(fired=FIRE+pd.Timedelta(seconds=5));bars=frame();bars.loc[bars.index[0],'High']=103
        self.run_resolver(bars);self.assertEqual(self.row()['outcome'],'pending')
    def test_forming_future_bars_cannot_resolve(self):
        fired=pd.Timestamp(NOW)-pd.Timedelta(seconds=30);self.setup_trade(fired=fired)
        bars=frame(index=pd.date_range(fired,periods=6,freq='min'));bars['High']=103
        self.run_resolver(bars);self.assertEqual(self.row()['outcome'],'pending')
    def test_impossible_ohlc_cannot_resolve(self):
        self.setup_trade();bars=frame();bars['High']=103.;bars['Low']=104.;bars['Close']=103.
        self.run_resolver(bars);self.assertEqual(self.row()['outcome'],'pending')
    def test_gap_in_history_cannot_be_skipped_before_later_target(self):
        self.setup_trade();bars=frame(index=pd.date_range(FIRE,periods=7,freq='min').delete(1));bars.loc[bars.index[2],'High']=103
        self.run_resolver(bars);self.assertEqual(self.row()['outcome'],'pending')
    def test_sell_bars_require_real_valid_quote_not_zero_spread_fallback(self):
        self.setup_trade(side='SELL');bars=frame();bars['Low']=97.9
        self.run_resolver(bars,tick={});self.assertEqual(self.row()['outcome'],'pending')
    def test_future_tick_cannot_resolve(self):
        self.setup_trade();self.tick(pd.Timestamp(NOW)+pd.Timedelta(seconds=1),102.1,102,102.2)
        self.run_resolver();self.assertEqual(self.row()['outcome'],'pending')
    def test_price_only_tick_cannot_be_executable_exit(self):
        self.setup_trade();self.tick(FIRE+pd.Timedelta(seconds=1),103,0,0)
        self.run_resolver();self.assertEqual(self.row()['outcome'],'pending')
    def test_crossed_tick_cannot_resolve(self):
        self.setup_trade();self.tick(FIRE+pd.Timedelta(seconds=1),103,104,102)
        self.run_resolver();self.assertEqual(self.row()['outcome'],'pending')
    def test_observed_stop_before_expiry_wins_over_late_timeout_check(self):
        fired=pd.Timestamp(NOW)-pd.Timedelta(hours=25);self.setup_trade(fired=fired)
        self.tick(fired+pd.Timedelta(seconds=1),95.1,95,95.2);self.run_resolver()
        self.assertEqual(self.row()['outcome'],'loss');self.assertEqual(self.row()['pnl_r'],-5)
    def test_corrupt_stored_setup_isolated_not_uncaught_conversion(self):
        self.setup_trade();conn=database.get_conn()
        try:conn.execute("UPDATE setups SET entry='corrupt'");conn.commit()
        finally:conn.close()
        self.run_resolver();self.assertEqual(self.row()['outcome'],'error')
    def test_tick_count_stops_at_first_exit_not_total_retained_rows(self):
        self.setup_trade();self.tick(FIRE+pd.Timedelta(seconds=1),95.1,95,95.2);self.tick(FIRE+pd.Timedelta(seconds=2),100,99.9,100.1)
        self.run_resolver();self.assertEqual(self.row()['bars_to_exit'],1)
    def test_bar_persistence_failure_propagates_not_silent_tick_fallback(self):
        self.setup_trade();bars=frame();bars.loc[bars.index[0],'High']=103
        with patch.object(database,'resolve_setup',side_effect=OSError('disk')),self.assertRaisesRegex(OSError,'disk'):self.run_resolver(bars)
    def test_valid_closed_buy_target_resolves(self):
        self.setup_trade();bars=frame();bars.loc[bars.index[1],'High']=103
        report=self.run_resolver(bars);row=self.row()
        self.assertEqual((row['outcome'],row['exit_price'],row['pnl_r']),('win',102.,2.))
        self.assertEqual(row['bars_to_exit'],2);self.assertEqual(report['resolved'],1)
    def test_single_fully_closed_bar_is_sufficient(self):
        fired=pd.Timestamp(NOW)-pd.Timedelta(minutes=1);self.setup_trade(fired=fired)
        self.run_resolver(frame(index=pd.DatetimeIndex([fired]),High=[103.]));self.assertEqual(self.row()['outcome'],'win')
    def test_valid_sell_target_uses_bid_ask_width_when_spread_omitted(self):
        self.setup_trade(side='SELL');bars=frame();bars['Low']=97.7
        q=quote(.2);del q['spread'];self.run_resolver(bars,tick=q)
        self.assertEqual(self.row()['outcome'],'win');self.assertEqual(self.row()['resolution_method'],'mt5_bars_spread_proxy')
    def test_valid_zero_width_quote_is_explicit_proxy(self):
        self.setup_trade(side='SELL');bars=frame();bars['Low']=97.9
        self.run_resolver(bars,tick=quote(0));self.assertEqual(self.row()['outcome'],'win')
        self.assertEqual(self.row()['resolution_method'],'mt5_bars_spread_proxy')
    def test_positive_spread_prevents_false_sell_target(self):
        self.setup_trade(side='SELL');bars=frame();bars['Low']=97.9
        self.run_resolver(bars,tick=quote(.4));self.assertEqual(self.row()['outcome'],'pending')
    def test_stale_naive_inconsistent_and_malformed_quotes_block_sell_bars(self):
        self.setup_trade(side='SELL');bars=frame();bars['Low']=97.9
        for q in [quote(time=NOW.replace(tzinfo=None)),quote(time=NOW-pd.Timedelta(seconds=31)),quote(spread=0),quote(bid=math.nan),quote(ask=99),quote(spread=True),{'spread':.2}]:
            with self.subTest(q=q):
                report=self.run_resolver(bars,tick=q);self.assertEqual(self.row()['outcome'],'pending');self.assertTrue(report['evidence_blocks'])
    def test_duplicate_naive_reversed_missing_and_off_grid_bars_are_rejected(self):
        self.setup_trade();base=frame();base['High']=103
        duplicate=base.copy();duplicate.index=pd.DatetimeIndex([base.index[0]]*6)
        naive=base.copy();naive.index=naive.index.tz_localize(None)
        missing=base.copy();idx=list(base.index);idx[2]=pd.NaT;missing.index=pd.DatetimeIndex(idx)
        shifted=base.copy();idx=list(base.index);idx[2]+=pd.Timedelta(seconds=5);shifted.index=pd.DatetimeIndex(idx)
        for bars in [duplicate,naive,missing,shifted,base.iloc[::-1]]:
            with self.subTest(index=str(bars.index)):
                self.run_resolver(bars);self.assertEqual(self.row()['outcome'],'pending')
    def test_nonfinite_boolean_and_missing_ohlc_are_rejected(self):
        self.setup_trade();base=frame();base['High']=103
        for bars in [base.assign(Close=math.inf),base.assign(Open=True),base.drop(columns=['Close']),base.assign(Low=-1)]:
            with self.subTest(columns=list(bars.columns)):
                self.run_resolver(bars);self.assertEqual(self.row()['outcome'],'pending')
    def test_only_closed_bars_are_used_when_future_target_is_present(self):
        self.setup_trade();idx=pd.date_range(FIRE,periods=8,freq='min');bars=frame(index=idx)
        bars.loc[pd.Timestamp(NOW),'High']=103.;self.run_resolver(bars);self.assertEqual(self.row()['outcome'],'pending')
    def test_unusable_bars_fall_back_to_valid_earlier_ticks(self):
        self.setup_trade(fired=FIRE+pd.Timedelta(seconds=5));bars=frame();bars['High']=103
        self.tick(FIRE+pd.Timedelta(seconds=10),95.1,95,95.2);report=self.run_resolver(bars)
        self.assertEqual((self.row()['outcome'],self.row()['resolution_method']),('loss','live'));self.assertTrue(report['evidence_blocks'])
    def test_stop_first_when_closed_bar_hits_both_levels(self):
        self.setup_trade();bars=frame();bars.loc[bars.index[0],['High','Low']]=[103,98]
        self.run_resolver(bars);row=self.row();self.assertEqual((row['outcome'],row['pnl_r']),('loss',-1.))
        self.assertEqual(row['max_adverse'],1.);self.assertEqual(row['max_favorable'],0.)
    def test_post_entry_bar_stop_gap_records_observed_open(self):
        self.setup_trade();bars=frame();bars.loc[bars.index[1],['Open','High','Low','Close']]=[95,100,94,96]
        self.run_resolver(bars);row=self.row();self.assertEqual((row['outcome'],row['exit_price'],row['pnl_r']),('loss',95.,-5.));self.assertEqual(row['resolution_method'],'mt5_bars_gap')
    def test_target_gap_remains_capped_and_observed_excursion_retained(self):
        self.setup_trade();bars=frame();bars.loc[bars.index[1],['Open','High','Low','Close']]=[105,106,104,105]
        self.run_resolver(bars);row=self.row();self.assertEqual((row['exit_price'],row['pnl_r']),(102.,2.));self.assertEqual(row['max_favorable'],5.)
    def test_tiny_positive_return_is_not_rounded_to_invalid_zero(self):
        self.setup_trade(entry=1.,sl=.5,tp=1.+1e-8)
        self.run_resolver(frame(Open=[1.]*6,High=[1.+1e-7]*6,Low=[.999]*6,Close=[1.]*6))
        self.assertEqual(self.row()['outcome'],'win');self.assertGreater(self.row()['pnl_r'],0);self.assertLess(self.row()['pnl_r'],.001)
    def test_sell_tick_uses_ask_not_midpoint(self):
        self.setup_trade(side='SELL');self.tick(FIRE+pd.Timedelta(seconds=1),97.9,97.7,98.1)
        self.run_resolver();self.assertEqual(self.row()['outcome'],'pending')
    def test_invalid_ticks_are_counted_then_valid_quote_can_resolve(self):
        self.setup_trade();self.tick(FIRE+pd.Timedelta(seconds=1),103,0,0);self.tick(FIRE+pd.Timedelta(seconds=2),103,104,102)
        self.tick(FIRE+pd.Timedelta(seconds=3),95.1,95,95.2);report=self.run_resolver()
        self.assertEqual(report['ignored_ticks'],2);self.assertEqual(self.row()['bars_to_exit'],1);self.assertEqual(self.row()['outcome'],'loss')
    def test_nonfinite_and_malformed_tick_rows_do_not_abort_other_quotes(self):
        self.setup_trade();self.tick(FIRE+pd.Timedelta(seconds=1),95.1,95,95.2)
        valid=database.get_ticks_since(FIRE.timestamp())[0]
        with patch.object(database,'get_ticks_since',return_value=[None,{'ts':math.nan},dict(valid,bid='bad'),valid]):
            report=self.run_resolver()
        self.assertEqual(report['ignored_ticks'],3);self.assertEqual(self.row()['outcome'],'loss')
    def test_future_firing_time_remains_blocked_pending(self):
        self.setup_trade(fired=pd.Timestamp(NOW)+pd.Timedelta(seconds=1));report=self.run_resolver()
        self.assertEqual(self.row()['outcome'],'pending');self.assertEqual(report['invalid_setups'],0);self.assertTrue(report['evidence_blocks'])
    def test_invalid_evaluation_time_rejected_before_sql(self):
        with patch.object(database,'get_pending_setups',side_effect=AssertionError('early read')):
            for value in [NOW.replace(tzinfo=None),'2026-10-10',True]:
                with self.subTest(value=value),self.assertRaises(ValueError):database.resolve_pending_via_ticks(as_of=value)
    def test_invalid_stored_record_does_not_abort_valid_later_setup(self):
        self.setup_trade();conn=database.get_conn()
        try:conn.execute("UPDATE setups SET entry='corrupt'");conn.commit()
        finally:conn.close()
        self.setup_trade(name='second');self.tick(FIRE+pd.Timedelta(seconds=1),95.1,95,95.2);report=self.run_resolver()
        self.assertEqual(report['invalid_setups'],1);self.assertEqual(report['resolved'],1);self.assertEqual(self.row()['outcome'],'loss')
    def test_deadline_quote_is_eligible_but_later_quote_is_not(self):
        fired=pd.Timestamp(NOW)-pd.Timedelta(hours=25);self.setup_trade(fired=fired)
        self.tick(fired+pd.Timedelta(days=1),95.1,95,95.2);self.run_resolver();self.assertEqual(self.row()['outcome'],'loss')
    def test_quote_after_deadline_cannot_be_used_as_exit(self):
        fired=pd.Timestamp(NOW)-pd.Timedelta(hours=25);self.setup_trade(fired=fired)
        self.tick(fired+pd.Timedelta(days=1,seconds=1),95.1,95,95.2);report=self.run_resolver()
        self.assertEqual(self.row()['outcome'],'expired');self.assertEqual(self.row()['pnl_r'],0);self.assertEqual(report['expired'],1)
    def test_exact_expiry_without_exit_remains_zero_return(self):
        self.setup_trade(fired=pd.Timestamp(NOW)-pd.Timedelta(days=1));self.run_resolver()
        self.assertEqual((self.row()['outcome'],self.row()['pnl_r']),('expired',0.))
    def test_tick_resolution_persistence_failure_is_visible(self):
        self.setup_trade();self.tick(FIRE+pd.Timedelta(seconds=1),95.1,95,95.2)
        with patch.object(database,'resolve_setup',side_effect=OSError('disk')),self.assertRaisesRegex(OSError,'disk'):self.run_resolver()
    def test_tick_query_failure_is_visible(self):
        self.setup_trade()
        with patch.object(database,'get_ticks_since',side_effect=OSError('read')),self.assertRaisesRegex(OSError,'read'):self.run_resolver()
    def test_feed_errors_are_diagnosed_and_valid_ticks_still_resolve(self):
        self.setup_trade(side='SELL');self.tick(FIRE+pd.Timedelta(seconds=1),103.1,103,103.2)
        def fail(*a,**k):raise OSError('transport')
        report=database.resolve_pending_via_ticks(NS(get_tick=fail,get_ohlcv=fail),as_of=NOW)
        self.assertEqual(self.row()['outcome'],'loss');self.assertEqual(len(report['evidence_blocks']),2)
    def test_derived_nonfinite_return_never_reaches_persistence(self):
        self.setup_trade(entry=1e-300,sl=.5e-300,tp=2e-300);self.tick(FIRE+pd.Timedelta(seconds=1),1e308,1e308,1e308)
        # Favorable exits are capped; an enormous adverse SELL quote cannot be.
        conn=database.get_conn()
        try:conn.execute("UPDATE setups SET direction='SELL',stop_loss=2e-300,take_profit=.5e-300");conn.commit()
        finally:conn.close()
        with self.assertRaises(ValueError):self.run_resolver()
        self.assertEqual(self.row()['outcome'],'pending')
    def test_actual_web_cycle_exposes_resolution_evidence_diagnostics(self):
        from test_v3_9_21_live_history import WebScannerHistoryTests,candles
        helper=WebScannerHistoryTests();self.addCleanup(helper.doCleanups)
        report={'checked':2,'resolved':0,'evidence_blocks':[{'source':'bars','reason':'intrabar entry'}]}
        called=[]
        def resolve(feed):called.append(feed);return report
        feed,checked,snapshot=helper.run_cycle({'M1':candles(),'M5':candles('M5')},persistence_hook=resolve)
        self.assertEqual(called,[feed]);self.assertEqual(snapshot['diag']['legacy_resolution'],report)
