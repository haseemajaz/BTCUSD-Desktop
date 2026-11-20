"""Reproductions for research execution surfaces and trustworthy reporting."""
import copy
import json
import math
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
from audit_log import AuditLogger
from calibration import BinnedCalibrator
from demo_report import build_report
from drift_monitor import DriftMonitor
from event_backtester import BacktestConfig, EventBacktester, block_bootstrap_equity, summarize
from research_backtest import load_ohlc
from trade_ledger import TradeLedger


def pattern(side='BUY', **changes):
    values = dict(signal=side, confidence=85, entry=100,
                  stop_loss=99 if side=='BUY' else 101,
                  take_profit=102 if side=='BUY' else 98, name='probe')
    values.update(changes)
    return SimpleNamespace(**values)


def frame(extra=(), **columns):
    rows = [(100,100.2,99.8,100), (100,100.2,99.8,100)] + list(extra)
    df = pd.DataFrame(rows, columns=['Open','High','Low','Close'],
        index=pd.date_range('2025-01-01', periods=len(rows), freq='15min', tz='UTC'))
    for key,value in columns.items(): df[key]=value
    return df


def run(df, side='BUY', **changes):
    cfg = dict(warmup_bars=2, spread=0, slippage=0, max_hold_bars=3)
    cfg.update(changes)
    return EventBacktester(BacktestConfig(**cfg)).run(df, lambda _: [pattern(side)])


class ResearchLineageAuditTests(unittest.TestCase):
    def test_mid_buy_stop_uses_bid_surface(self):
        trade = run(frame([(100,100.5,99.1,100)]), spread=.4)[0]
        self.assertEqual(trade.exit_reason, 'STOP')
        self.assertEqual(trade.exit_price, 99)

    def test_mid_sell_stop_uses_ask_surface(self):
        trade = run(frame([(100,100.9,99.5,100)]), side='SELL', spread=.4)[0]
        self.assertEqual(trade.exit_reason, 'STOP')
        self.assertEqual(trade.exit_price, 101)

    def test_mid_buy_target_requires_executable_bid_cross(self):
        trade = run(frame([(100,102.1,99.5,101.8)]), spread=.4)[0]
        self.assertEqual(trade.exit_reason, 'TIME')
        self.assertEqual(trade.exit_price, 101.6)

    def test_mid_sell_target_requires_executable_ask_cross(self):
        trade = run(frame([(100,100.5,97.9,98.2)]), side='SELL', spread=.4)[0]
        self.assertEqual(trade.exit_reason, 'TIME')
        self.assertEqual(trade.exit_price, 98.4)

    def test_buy_research_target_gap_is_capped(self):
        trade = run(frame([(100,100.5,99.5,100), (110,111,109,110)]))[0]
        self.assertEqual(trade.exit_reason, 'TARGET_GAP')
        self.assertEqual((trade.exit_price,trade.pnl_r), (102,2))

    def test_sell_research_target_gap_is_capped(self):
        trade = run(frame([(100,100.5,99.5,100), (90,91,89,90)]), side='SELL')[0]
        self.assertEqual((trade.exit_price,trade.pnl_r), (98,2))

    def test_missing_spread_after_entry_cannot_delete_open_trade(self):
        df=frame([(100,100.3,99.7,100), (90,91,89,90)], SpreadPx=[.1,.1,.1,math.nan])
        with self.assertRaisesRegex(ValueError, 'open trade'):
            run(df, spread_column='SpreadPx')

    def test_reanchor_cannot_rescue_wrong_side_original_geometry(self):
        df=frame([(100,103,99.5,102)])
        tester=EventBacktester(BacktestConfig(warmup_bars=2,spread=0,slippage=0,level_policy='reanchor'))
        self.assertEqual(tester.run(df,lambda _: [pattern(take_profit=98)]), [])
        self.assertEqual(tester.rejections['invalid_signal_geometry'],1)

    def test_confidence_over_100_is_not_selected(self):
        tester=EventBacktester(BacktestConfig(warmup_bars=2,spread=0,slippage=0))
        self.assertEqual(tester.run(frame([(100,103,99.5,102)]),lambda _: [pattern(confidence=101)]), [])
        self.assertEqual(tester.rejections['invalid_confidence'],1)

    def test_probability_floor_requires_calibrator(self):
        with self.assertRaisesRegex(ValueError,'calibrat'):
            run(frame([(100,103,99.5,102)]),min_calibrated_probability=.9)

    def test_calibration_from_future_is_rejected(self):
        cal=BinnedCalibrator().fit([{'confidence':85,'won':True}], fitted_through='2026-01-01T00:00:00+00:00')
        tester=EventBacktester(BacktestConfig(warmup_bars=2,spread=0,slippage=0),cal)
        with self.assertRaisesRegex(ValueError,'chronology'):
            tester.run(frame([(100,103,99.5,102)]),lambda _: [pattern()])

    def test_calibration_cutoff_must_be_aware_and_present(self):
        for cutoff in [None,'2024-12-31','bad']:
            with self.subTest(cutoff=cutoff):
                cal=BinnedCalibrator().fit([{'confidence':85,'won':True}], fitted_through=cutoff)
                with self.assertRaisesRegex(ValueError,'fitted_through'):
                    EventBacktester(BacktestConfig(warmup_bars=2),cal).run(
                        frame([(100,103,99.5,102)]),lambda _: [pattern()])

    def test_calibration_support_nan_cannot_bypass_minimum(self):
        cal=SimpleNamespace(fitted_through='2024-12-31T00:00:00+00:00',
            predict_details=lambda _: {'probability':.9,'samples':math.nan})
        tester=EventBacktester(BacktestConfig(warmup_bars=2,min_calibration_samples=10),cal)
        with self.assertRaisesRegex(ValueError,'support'):
            tester.run(frame([(100,103,99.5,102)]),lambda _: [pattern()])

    def test_derived_cash_overflow_is_not_published(self):
        with self.assertRaisesRegex(ValueError,'non-finite'):
            run(frame([(100,103,99.5,102)]),contract_size=1e308,lot_size=10)

    def test_summary_equity_curve_uses_exit_order(self):
        first=run(frame([(100,103,99.5,102)]))[0]
        a,b,c=copy.deepcopy(first),copy.deepcopy(first),copy.deepcopy(first)
        a.exit_time=pd.Timestamp('2025-01-01T03:00:00Z')
        b.signal_time=pd.Timestamp('2025-01-01T00:30:00Z'); b.entry_time=pd.Timestamp('2025-01-01T00:45:00Z')
        b.exit_time=pd.Timestamp('2025-01-01T01:00:00Z'); b.exit_price=99; b.pnl_r=b.pnl_cash=-1; b.exit_reason='STOP'
        c.signal_time=pd.Timestamp('2025-01-01T00:45:00Z'); c.entry_time=pd.Timestamp('2025-01-01T01:00:00Z')
        c.exit_time=pd.Timestamp('2025-01-01T04:00:00Z'); c.exit_price=99; c.pnl_r=c.pnl_cash=-1; c.exit_reason='STOP'
        report=summarize([a,b,c],bootstrap_samples=10)
        self.assertEqual(report['equity_curve'][0]['cum_r'],-1)
        self.assertEqual(report['max_drawdown_r'],1)

    def test_summary_rejects_nonfinite_cash_and_costs(self):
        trade=run(frame([(100,103,99.5,102)]))[0]
        for field in ['pnl_cash','estimated_cost_cash']:
            with self.subTest(field=field):
                broken=copy.deepcopy(trade); setattr(broken,field,math.inf)
                with self.assertRaisesRegex(ValueError,'non-finite'):
                    summarize([broken],bootstrap_samples=10)

    def test_bootstrap_derived_overflow_fails_closed(self):
        with self.assertRaisesRegex(ValueError,'non-finite'):
            block_bootstrap_equity([SimpleNamespace(pnl_r=1e308)],n_simulations=1,n_trades=2)

    def test_research_csv_preserves_and_rejects_reversed_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'bars.csv'; frame([(100,103,99.5,102)]).iloc[::-1].to_csv(path,index_label='time')
            with self.assertRaisesRegex(ValueError,'chronological'):
                load_ohlc(path)

    def test_research_csv_does_not_invent_timezone(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'bars.csv'; df=frame([(100,103,99.5,102)]); df.index=df.index.tz_localize(None)
            df.to_csv(path,index_label='time')
            with self.assertRaisesRegex(ValueError,'timezone'):
                load_ohlc(path)

    def test_single_frame_research_honors_requested_news_gate(self):
        import research_backtest
        with tempfile.TemporaryDirectory() as tmp:
            bars=Path(tmp)/'bars.csv'; frame([(100,103,99.5,102)]).to_csv(bars,index_label='time')
            news=Path(tmp)/'news.csv'; news.write_text('time_utc,currency,impact,title\n2025-01-01T00:45:00+00:00,USD,HIGH,event\n')
            observed=[]
            def fake_run(_self,df,signal_fn,**kwargs):
                observed.extend(signal_fn(df)); return []
            with patch('sys.argv',['research_backtest.py',str(bars),'--news-calendar',str(news),'--output',str(Path(tmp)/'out.json')]),\
                 patch.object(research_backtest.EventBacktester,'run',fake_run),\
                 patch.object(research_backtest,'run_detectors',return_value=[pattern()]):
                research_backtest.main()
            self.assertEqual(observed,[])

    def test_research_rejects_duplicate_base_frame(self):
        import research_backtest
        with tempfile.TemporaryDirectory() as tmp:
            bars=Path(tmp)/'bars.csv'; frame([(100,103,99.5,102)]).to_csv(bars,index_label='time')
            with patch('sys.argv',['research_backtest.py',str(bars),'--frame','M15='+str(bars),'--output',str(Path(tmp)/'out.json')]):
                with self.assertRaisesRegex(ValueError,'duplicate'):
                    research_backtest.main()

    def test_audit_payload_cannot_override_lineage_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            logger=AuditLogger(Path(tmp)/'audit.jsonl')
            for field in ['event_hash','previous_event_hash','event_type','event_time_utc','rule_version']:
                with self.subTest(field=field),self.assertRaisesRegex(ValueError,'reserved'):
                    logger.write('test',{field:'injected'})

    def test_audit_refuses_append_after_corrupt_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'audit.jsonl'; logger=AuditLogger(path); logger.write('test',{'a':1})
            path.write_text(path.read_text()+'{broken\n'); before=path.read_bytes()
            with self.assertRaises(ValueError): logger.write('next',{'a':2})
            self.assertEqual(path.read_bytes(),before)

    def event_files(self,tmp,approved=True,portfolio=None):
        audit=Path(tmp)/'audit.jsonl'; outcomes=Path(tmp)/'outcomes.csv'
        context={'regime':{'name':'RANGING'}}
        if portfolio is not None: context['portfolio_risk']={'allowed':portfolio}
        AuditLogger(audit).write('signal_decision',{'side':'BUY','grade':'A',
            'trade_plan':{'approved':approved},'filter_context':context})
        key=json.loads(audit.read_text())['event_hash']
        outcomes.write_text('event_hash,pnl_r\n'+key+',1\n')
        return audit,outcomes,key

    def test_demo_report_verifies_actual_audit_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit,outcomes,_=self.event_files(tmp)
            row=json.loads(audit.read_text()); row['side']='SELL'; audit.write_text(json.dumps(row)+'\n')
            with self.assertRaisesRegex(ValueError,'audit'):
                build_report(audit,outcomes)

    def test_demo_report_rejects_blocked_plan_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit,outcomes,_=self.event_files(tmp,approved=False)
            with self.assertRaisesRegex(ValueError,'blocked'):
                build_report(audit,outcomes)

    def test_demo_report_rejects_portfolio_blocked_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit,outcomes,_=self.event_files(tmp,portfolio=False)
            with self.assertRaisesRegex(ValueError,'blocked'):
                build_report(audit,outcomes)

    def test_demo_report_rejects_unknown_outcome_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit,outcomes,key=self.event_files(tmp)
            outcomes.write_text('event_hash,pnl_r\n'+key+',1\nmissing,2\n')
            with self.assertRaisesRegex(ValueError,'unknown'):
                build_report(audit,outcomes)

    def test_demo_report_does_not_accept_string_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit,outcomes,_=self.event_files(tmp,approved='false')
            with self.assertRaisesRegex(ValueError,'boolean'):
                build_report(audit,outcomes)

    def test_drift_quarantines_null_or_sign_inconsistent_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger=TradeLedger(Path(tmp)/'ledger.db')
            self.addCleanup(ledger.close)
            with ledger.db:
                ledger.db.execute("INSERT INTO signals(signal_id,created_utc) VALUES ('x','now')")
                ledger.db.execute("INSERT INTO trades(signal_id,status,side,symbol,opened_utc,pattern,pnl_r) VALUES ('x','WIN','BUY','BTCUSD','now','probe',NULL)")
            for value in [None,-1]:
                with ledger.db: ledger.db.execute('UPDATE trades SET pnl_r=?',(value,))
                result=DriftMonitor(ledger).evaluate('probe')
                self.assertTrue(result.quarantined)
                self.assertIn('invalid',result.reason)

    def test_drift_bad_config_returns_quarantine_not_exception(self):
        for value in [None,'bad',True]:
            with self.subTest(value=value):
                result=DriftMonitor(SimpleNamespace(),min_win_rate=value).evaluate('probe')
                self.assertTrue(result.quarantined)

    def test_flat_cash_reconciles_spread_slippage_and_commission(self):
        for basis in ['mid','bid']:
            for side in ['BUY','SELL']:
                with self.subTest(basis=basis,side=side):
                    trade=run(frame([(100,100,100,100)]),side=side,spread=.4,slippage=.1,
                              commission_per_lot_per_side=5,max_hold_bars=1,bar_price_basis=basis)[0]
                    self.assertEqual(trade.pnl_cash,-.7)
                    self.assertEqual(trade.estimated_cost_cash,.7)

    def test_mid_target_does_not_charge_exit_spread_twice(self):
        trade=run(frame([(100,103,99.5,102.5)]),spread=.4,slippage=.1,
                  commission_per_lot_per_side=5)[0]
        self.assertEqual(trade.exit_price,101.9)
        self.assertEqual(trade.pnl_cash,1.5)

    def test_stop_gap_preserves_observed_executable_price(self):
        trade=run(frame([(100,100.3,99.7,100),(90,91,89,90)]),spread=.4)[0]
        self.assertEqual(trade.exit_reason,'STOP_GAP')
        self.assertEqual(trade.exit_price,89.8)
        self.assertLess(trade.pnl_r,-1)

    def test_past_supported_calibrator_is_accepted(self):
        cal=BinnedCalibrator().fit([{'confidence':85,'won':True} for _ in range(20)],
                                   fitted_through='2024-12-31T00:00:00+00:00')
        tester=EventBacktester(BacktestConfig(warmup_bars=2,spread=0,slippage=0,
            min_calibrated_probability=.9,min_calibration_samples=10),cal)
        trades=tester.run(frame([(100,103,99.5,102)]),lambda _: [pattern()])
        self.assertEqual(len(trades),1)
        self.assertGreater(trades[0].calibrated_probability,.9)

    def test_csv_explicit_offset_is_normalized_without_sorting(self):
        with tempfile.TemporaryDirectory() as tmp:
            df=frame([(100,103,99.5,102)]); df.index=df.index.tz_convert('Asia/Karachi')
            path=Path(tmp)/'bars.csv'; df.to_csv(path,index_label='time')
            loaded=load_ohlc(path)
            self.assertEqual(str(loaded.index.tz),'UTC')
            self.assertTrue(loaded.index.equals(df.index.tz_convert('UTC')))

    def test_csv_rejects_case_colliding_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'bars.csv'
            path.write_text('time,Open,open,High,Low,Close\n2025-01-01T00:00:00Z,100,100,101,99,100\n')
            with self.assertRaisesRegex(ValueError,'duplicate'):
                load_ohlc(path)

    def test_audit_missing_link_is_not_accepted_as_a_valid_chain(self):
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'audit.jsonl'; logger=AuditLogger(path); logger.write('test',{'a':1})
            record=json.loads(path.read_text()); record.pop('previous_event_hash'); record.pop('event_hash')
            record['event_hash']=hashlib.sha256(json.dumps(record,sort_keys=True,default=str,allow_nan=False).encode()).hexdigest()
            path.write_text(json.dumps(record)+'\n')
            self.assertFalse(logger.verify_chain()['ok'])

    def test_final_admission_denial_blocks_demo_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit,outcomes,key=self.event_files(tmp)
            AuditLogger(audit).write('paper_admission',{'decision_event_hash':key,
                'signal_id':'sid','trade_id':None,'portfolio_risk':{'allowed':False}})
            with self.assertRaisesRegex(ValueError,'blocked'):
                build_report(audit,outcomes)

    def test_calibrator_rejects_boolean_controls_and_out_of_score_domain(self):
        with self.assertRaises(ValueError): BinnedCalibrator(prior_wins=True)
        cal=BinnedCalibrator()
        for confidence in [True,100.5]:
            with self.subTest(confidence=confidence),self.assertRaises(ValueError):
                cal.fit([{'confidence':confidence,'won':True}])
        cal.fit([{'confidence':85,'won':True}])
        with self.assertRaises(ValueError): cal.evaluate([],bins=True)

    def test_summary_aggregate_overflow_is_rejected(self):
        trade=run(frame([(100,103,99.5,102)]))[0]
        trade.pnl_r=trade.pnl_cash=1e308
        with self.assertRaisesRegex(ValueError,'non-finite'):
            summarize([trade,copy.deepcopy(trade)],bootstrap_samples=10)

    def test_summary_rejects_string_return_metadata_cleanly(self):
        trade=run(frame([(100,103,99.5,102)]))[0]; trade.pnl_r='2'
        with self.assertRaises(ValueError): summarize([trade],bootstrap_samples=10)

    def test_bootstrap_event_sequence_is_exit_chronological(self):
        first=run(frame([(100,103,99.5,102)]))[0]
        trades=[copy.deepcopy(first) for _ in range(3)]
        for i,(trade,value) in enumerate(zip(trades,[2,-1,1])):
            trade.exit_time=pd.Timestamp('2025-01-01T01:00:00Z')+pd.Timedelta(hours=i)
            trade.pnl_r=trade.pnl_cash=value
        kwargs=dict(n_simulations=4,n_trades=8,block_size=3,seed=7)
        self.assertEqual(block_bootstrap_equity(trades,**kwargs),
                         block_bootstrap_equity(list(reversed(trades)),**kwargs))

    def test_walk_forward_runs_valid_calibration_with_zero_embargo(self):
        from walk_forward import run_walk_forward
        df=pd.DataFrame({'Open':[100]*40,'High':[103]*40,'Low':[99.5]*40,'Close':[102]*40},
            index=pd.date_range('2025-01-01',periods=40,freq='15min',tz='UTC'))
        cfg=BacktestConfig(warmup_bars=2,spread=0,slippage=0,max_hold_bars=1)
        reports=run_walk_forward(df,lambda _: [pattern()],cfg,confidence_candidates=(75,),
            train_bars=20,test_bars=10,embargo_bars=0,min_train_trades=1,
            min_calibrated_probability=0,min_calibration_samples=0)
        self.assertEqual(len(reports),2)
        self.assertTrue(all(report['test']['trades']==5 for report in reports))
        self.assertTrue(all(report['calibration_validation']['samples']==5 for report in reports))

    def test_report_accepts_verified_final_admission_and_zero_return(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit,outcomes,key=self.event_files(tmp,portfolio=True)
            AuditLogger(audit).write('paper_admission',{'decision_event_hash':key,
                'signal_id':'sid','trade_id':1,'portfolio_risk':{'allowed':True}})
            outcomes.write_text('event_hash,pnl_r,side,status\n'+key+',0,BUY,EXPIRED\n')
            report=build_report(audit,outcomes)
            self.assertEqual(report['approved'],1)
            self.assertEqual(report['admission_linked_signals'],1)
            self.assertEqual(report['completed_outcomes'],1)
            self.assertEqual(report['overall']['total_r'],0)

    def test_zero_r_is_breakeven_not_a_losing_trade(self):
        winner=run(frame([(100,103,99.5,102)]))[0]
        flat,loser=copy.deepcopy(winner),copy.deepcopy(winner)
        flat.pnl_r=flat.pnl_cash=0; flat.exit_price=100; flat.exit_reason='TIME'
        loser.pnl_r=loser.pnl_cash=-2; loser.exit_price=98; loser.exit_reason='STOP_GAP'
        report=summarize([winner,flat,loser],bootstrap_samples=10)
        self.assertEqual(report['breakeven'],1)
        self.assertEqual(report['losses'],1)
        self.assertEqual(report['avg_loss_r'],-2)
        self.assertEqual(report['equity_curve'][1]['outcome'],'flat')

    def test_live_audit_writer_refuses_deleted_history_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'audit.jsonl'; logger=AuditLogger(path); logger.write('one',{'a':1})
            path.unlink()
            with self.assertRaisesRegex(ValueError,'history'):
                logger.write('two',{'a':2})
            self.assertFalse(path.exists())

    def test_live_audit_writer_refuses_valid_prefix_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'audit.jsonl'; logger=AuditLogger(path)
            logger.write('one',{'a':1}); logger.write('two',{'a':2})
            first=path.read_text().splitlines()[0]+'\n'; path.write_text(first)
            with self.assertRaisesRegex(ValueError,'history'):
                logger.write('three',{'a':3})
            self.assertEqual(path.read_text(),first)
