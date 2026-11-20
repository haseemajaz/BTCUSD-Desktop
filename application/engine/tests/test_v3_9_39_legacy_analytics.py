"""Reporting integrity and numerical/chronological bounds; temporary SQLite."""
import inspect,io,json,math,tempfile,unittest
from contextlib import redirect_stdout
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
import database

BASE=datetime(2026,1,1,tzinfo=timezone.utc)
NOW=BASE+timedelta(days=1)

class LegacyAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=patch.multiple(database,DB_PATH=Path(self.tmp.name)/'test.db',DATA_DIR=Path(self.tmp.name));p.start();self.addCleanup(p.stop)
        with redirect_stdout(io.StringIO()):database.init_db()
    def change(self,sid,**kwargs):
        conn=database.get_conn()
        try:conn.execute('UPDATE setups SET '+','.join(k+'=?' for k in kwargs)+' WHERE id=?',(*kwargs.values(),sid));conn.commit()
        finally:conn.close()
    def trade(self,outcome='win',r=2.,fire=0,close=1,side=None,**kwargs):
        side=side or ('SELL' if r<0 else 'BUY')
        row=dict(name='audit strategy',direction=side,timeframe='M1',entry=100.,sl=99. if side=='BUY' else 101.,tp=102. if side=='BUY' else 98.,confidence=85.,grade='A');row.update(kwargs)
        sid=database.save_setup(row)
        if outcome!='pending':
            exit_price=0. if outcome in {'expired','error'} else row['entry']+(1 if side=='BUY' else -1)*r*abs(row['entry']-row['sl'])
            database.resolve_setup(sid,outcome,exit_price,r)
        stamp=BASE+timedelta(minutes=fire);ended=BASE+timedelta(minutes=close)
        self.change(sid,fired_ts=stamp.timestamp(),fired_at=stamp.isoformat(),exit_ts='' if outcome=='pending' else ended.isoformat())
        return sid
    def report(self):
        if 'as_of' in inspect.signature(database.get_backtest_analytics).parameters:return database.get_backtest_analytics(as_of=NOW)
        return database.get_backtest_analytics()
    def test_unknown_outcome_blocks_metrics(self):
        self.trade();sid=self.trade();self.change(sid,outcome='tampered');self.assertFalse(self.report()['ready'])
    def test_error_record_blocks_apparently_healthy_metrics(self):
        self.trade();self.trade('error',0.);self.assertFalse(self.report()['ready'])
    def test_corrupt_expired_row_cannot_publish_infinity(self):
        self.trade();sid=self.trade('expired',0.);self.change(sid,pnl_r=math.inf);self.assertFalse(self.report()['ready'])
    def test_invalid_pending_record_blocks_metrics(self):
        self.trade();sid=self.trade('pending');self.change(sid,confidence=math.inf);self.assertFalse(self.report()['ready'])
    def test_wrong_side_geometry_blocks_metrics(self):
        sid=self.trade();self.change(sid,stop_loss=101.);self.assertFalse(self.report()['ready'])
    def test_exit_return_contradiction_blocks_metrics(self):
        sid=self.trade();self.change(sid,pnl_r=99.);self.assertFalse(self.report()['ready'])
    def test_reversed_completion_time_blocks_metrics(self):
        self.trade(fire=2,close=1);self.assertFalse(self.report()['ready'])
    def test_scalar_and_text_firing_time_must_agree(self):
        sid=self.trade();self.change(sid,fired_at=(BASE+timedelta(minutes=5)).isoformat());self.assertFalse(self.report()['ready'])
    def test_aggregate_overflow_never_publishes_ready_nonfinite_payload(self):
        self.trade(r=1e308);self.trade(r=1e308,fire=2,close=3);report=self.report()
        self.assertFalse(report['ready']);json.dumps(report,allow_nan=False)
    def test_signed_total_preserves_small_return_under_cancellation(self):
        self.trade(r=1e16);self.trade(r=1.,fire=2,close=3);self.trade('loss',-1e16,fire=4,close=5)
        self.assertEqual(self.report()['total_r'],1.)
    def test_equity_and_drawdown_use_completion_order(self):
        self.trade(r=2,fire=0,close=3);self.trade('loss',-1,fire=1,close=2);self.trade('loss',-1,fire=2,close=4)
        report=self.report();self.assertEqual(report['equity_curve'][0]['outcome'],'loss');self.assertEqual(report['max_drawdown_r'],1.)
    def test_recent_records_use_completion_order(self):
        a=self.trade(fire=0,close=3);b=self.trade('loss',-1,fire=1,close=2);c=self.trade('expired',0,fire=2,close=4)
        self.assertEqual([r['id'] for r in self.report()['recent_trades']],[c,a,b])
    def test_valid_metrics_preserve_win_loss_contract(self):
        self.trade();self.trade('loss',-1,fire=2,close=3);self.trade('expired',0,fire=4,close=5)
        r=self.report();self.assertTrue(r['ready']);self.assertEqual((r['total_trades'],r['resolved_records'],r['win_rate'],r['expectancy']),(2,3,50.,.5));self.assertEqual(r['profit_factor'],2.)
    def test_empty_database_is_not_ready(self):
        r=self.report();self.assertFalse(r['ready']);self.assertEqual(r['total'],0);json.dumps(r,allow_nan=False)
    def test_valid_pending_only_has_no_completed_metrics(self):
        self.trade('pending');r=self.report();self.assertFalse(r['ready']);self.assertEqual(r['pending'],1);self.assertNotIn('total_r',r)
    def test_valid_expiry_only_has_no_decided_metrics(self):
        self.trade('expired',0);r=self.report();self.assertFalse(r['ready']);self.assertEqual(r['expired'],1)
    def test_expiry_remains_excluded_from_decided_curve(self):
        self.trade();self.trade('expired',0,fire=2,close=3);r=self.report()
        self.assertEqual(len(r['equity_curve']),1);self.assertEqual(len(r['recent_trades']),2);self.assertEqual(r['expectancy'],2.)
    def test_unknown_only_is_validated_before_sample_count(self):
        sid=self.trade();self.change(sid,outcome='mystery');r=self.report();self.assertEqual(r['invalid_completed_records'],1);self.assertFalse(r['ready'])
    def test_error_only_requires_review(self):
        self.trade('error',0);r=self.report();self.assertFalse(r['ready']);self.assertEqual(r['invalid_completed_records'],1)
    def test_future_firing_time_blocks_without_mutation(self):
        sid=self.trade();future=NOW+timedelta(seconds=1);self.change(sid,fired_at=future.isoformat(),fired_ts=future.timestamp())
        self.assertFalse(self.report()['ready']);conn=database.get_conn()
        try:self.assertEqual(conn.execute('SELECT outcome FROM setups').fetchone()[0],'win')
        finally:conn.close()
    def test_future_completion_time_blocks_metrics(self):
        sid=self.trade();self.change(sid,exit_ts=(NOW+timedelta(seconds=1)).isoformat());self.assertFalse(self.report()['ready'])
    def test_naive_and_invalid_completion_time_rejected(self):
        sid=self.trade()
        for text in ['',BASE.replace(tzinfo=None).isoformat(),'not a time']:
            with self.subTest(text=text):self.change(sid,exit_ts=text);self.assertFalse(self.report()['ready'])
    def test_offset_timestamps_are_canonicalized_to_utc(self):
        sid=self.trade();offset=timezone(timedelta(hours=5));self.change(sid,fired_at=BASE.astimezone(offset).isoformat(),exit_ts=(BASE+timedelta(minutes=1)).astimezone(offset).isoformat())
        r=self.report();self.assertTrue(r['ready']);self.assertEqual(r['equity_curve'][0]['ts'],(BASE+timedelta(minutes=1)).isoformat())
    def test_stored_rr_must_match_geometry(self):
        sid=self.trade();self.change(sid,rr=100);self.assertFalse(self.report()['ready'])
    def test_metadata_and_excursion_validation_is_independent(self):
        sid=self.trade();conn=database.get_conn()
        try:original=dict(conn.execute('SELECT * FROM setups').fetchone())
        finally:conn.close()
        for key,value in [('name',''),('grade','X'),('timeframe','BAD'),('notes',b'invalid blob'),('confluence_cats','[NaN]'),('confluence_cats',b'[]'),('confluence_cats','{}'),('max_adverse',-1),('max_favorable',math.inf),('bars_to_exit',1.5),('confluence_score',-1),('resolution_method','')]:
            with self.subTest(key=key):
                self.change(sid,**{key:value});self.assertFalse(self.report()['ready']);self.change(sid,**{key:original[key]})
        self.assertTrue(self.report()['ready'])
    def test_nonzero_expiry_return_is_not_silently_excluded(self):
        self.trade();sid=self.trade('expired',0);self.change(sid,pnl_r=-.5);self.assertFalse(self.report()['ready'])
    def test_nonzero_expiry_exit_marker_is_invalid(self):
        self.trade();sid=self.trade('expired',0);self.change(sid,exit_price=100);self.assertFalse(self.report()['ready'])
    def test_pending_terminal_evidence_is_invalid(self):
        self.trade();sid=self.trade('pending')
        for key,value in [('pnl_r',1),('exit_price',100),('exit_ts',BASE.isoformat())]:
            with self.subTest(key=key):
                self.change(sid,**{key:value});self.assertFalse(self.report()['ready']);self.change(sid,**{key:'' if key=='exit_ts' else 0})
    def test_documented_historical_target_rounding_is_accepted(self):
        sid=self.trade(r=1.23,tp=101.2349);self.change(sid,exit_price=101.2349);self.assertTrue(self.report()['ready'])
    def test_documented_historical_gap_rounding_is_accepted(self):
        sid=self.trade('loss',-1);self.change(sid,exit_price=100.99996);self.assertTrue(self.report()['ready'])
    def test_equal_completion_times_use_stable_id_order(self):
        a=self.trade(fire=0,close=2);b=self.trade('loss',-1,fire=1,close=2);r=self.report()
        self.assertEqual([x['id'] for x in r['equity_curve']],[a,b]);self.assertEqual([x['id'] for x in r['recent_trades']],[b,a])
    def test_no_win_and_no_loss_profit_factor_contracts(self):
        sid=self.trade('loss',-1);r=self.report();self.assertTrue(r['ready']);self.assertEqual(r['profit_factor'],0.)
        self.change(sid,outcome='win',direction='BUY',stop_loss=99,take_profit=102,rr=2,exit_price=102,pnl_r=2)
        r=self.report();self.assertTrue(r['ready']);self.assertIsNone(r['profit_factor'])
    def test_strategy_grade_timeframe_groups_and_json_remain_consistent(self):
        self.trade(name='EMA Cross');self.trade('loss',-1,fire=2,close=3,name='EMA Retest');r=self.report()
        self.assertEqual(r['by_strategy']['EMA Signal']['total_r'],1.);self.assertEqual(r['by_grade']['A']['total'],2);self.assertEqual(r['by_timeframe']['M1']['total'],2);json.dumps(r,allow_nan=False)
    def test_profit_factor_overflow_blocks_ready_report(self):
        self.trade(r=1e308);self.trade('loss',-1e-15,fire=2,close=3,sl=1e300,tp=50.)
        r=self.report();self.assertFalse(r['ready']);self.assertTrue(r['invalid_aggregate_values']);json.dumps(r,allow_nan=False)
    def test_invalid_evaluation_time_fails_before_database_read(self):
        with patch.object(database,'get_conn',side_effect=AssertionError('opened too early')):
            for as_of in [NOW.replace(tzinfo=None),True,'2026-01-02']:
                with self.subTest(as_of=as_of),self.assertRaises(ValueError):database.get_backtest_analytics(as_of=as_of)
    def test_http_report_carries_blocked_validation_not_nonfinite_metrics(self):
        import server
        sid=self.trade();self.change(sid,confidence=math.inf)
        with server.app.test_client() as client:response=client.get('/api/db/backtest')
        self.assertEqual(response.status_code,200);r=response.get_json();self.assertFalse(r['ready']);self.assertEqual(r['invalid_completed_records'],1);json.dumps(r,allow_nan=False)
