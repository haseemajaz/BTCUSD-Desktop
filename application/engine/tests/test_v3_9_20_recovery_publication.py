"""Regression coverage for scanner gating, unique admission, and API evidence."""
import ast
import copy
import io
import json
import math
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import MagicMock, patch

import alerts
import server
from alerts import AlertDeduplicator
from integrity_check import verify_runtime_json
from patterns import Pattern, PatternType, Direction
from portfolio_risk import PortfolioRiskGuard
from signal_lifecycle import qualify_live_pattern
from trade_ledger import TradeLedger
from test_mt5_feed_safety import FakeMT5, load_feed


def pattern():
    p=Pattern(name='Bullish Engulfing',ptype=PatternType.CANDLE,direction=Direction.BULLISH,
        confidence=85,timeframe='M1',timestamp=datetime.now(timezone.utc)-timedelta(minutes=1,seconds=2),
        entry=100,stop_loss=99,take_profit=104)
    p._grade='A'; return p


def scanner_tree():
    return ast.parse(Path('scanner.py').read_text())


def bind_method(obj,name,extra=None):
    cls=next(n for n in scanner_tree().body if isinstance(n,ast.ClassDef) and n.name=='BTCUSDScanner')
    node=next((n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name==name),None)
    if node is None:return False
    import runtime_utils
    env=dict(datetime=datetime,timezone=timezone,timedelta=timedelta,qualify_live_pattern=qualify_live_pattern,
             time=SimpleNamespace(sleep=lambda _:None),finite_number=runtime_utils.finite_number,
             save_export_snapshot=MagicMock())
    env.update(extra or {})
    exec(compile(ast.fix_missing_locations(ast.Module(body=[copy.deepcopy(node)],type_ignores=[])),'scanner.py','exec'),env)
    setattr(obj,name,MethodType(env[name],obj)); return True


class RecoveryPublicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.ledger=TradeLedger(Path(self.tmp.name)/'ledger.db');self.addCleanup(self.ledger.close)
        self.p=pattern()
        self.plan=SimpleNamespace(approved=True,reason='test',entry=100,stop_loss=99,take_profit=104,
                                  lots=.1,risk_amount=1,risk_pct=.5)

    def signal(self):
        return self.ledger.record_signal('BTCUSD',self.p,self.plan,{})

    def test_vote_block_does_not_consume_alert_cooldown(self):
        # Execute the actual candidate loop through its vote-block branch.
        loop_fn=next(n for n in ast.walk(scanner_tree()) if isinstance(n,ast.FunctionDef) and n.name=='_loop')
        loop=copy.deepcopy(next(n for n in ast.walk(loop_fn) if isinstance(n,ast.For)
             and ast.unparse(n.target)=='(tf, patterns)' and ast.unparse(n.iter)=='filtered.items()'))
        vote_if=next(n for n in ast.walk(loop) if isinstance(n,ast.If)
                     and ast.unparse(n.test)=='vote_result.side != p.signal')
        for owner in ast.walk(loop):
            if hasattr(owner,'body') and isinstance(owner.body,list) and vote_if in owner.body:
                owner.body=owner.body[:owner.body.index(vote_if)+1];break
        dedup=AlertDeduplicator();scn=SimpleNamespace(dedup=dedup,audit=SimpleNamespace(write=MagicMock()))
        env=dict(self=scn,filtered={'M1':[self.p]},vote_result=SimpleNamespace(side='SELL',reason='blocked'))
        with redirect_stdout(io.StringIO()):
            exec(compile(ast.fix_missing_locations(ast.Module(body=[loop],type_ignores=[])),'scanner.py','exec'),env)
        self.assertTrue(dedup.should_alert(self.p))

    def test_aborted_alert_reservation_is_retryable(self):
        dedup=AlertDeduplicator()
        with dedup.reserve(self.p) as slot:self.assertIsNotNone(slot)
        self.assertTrue(dedup.should_alert(self.p))

    def test_committed_reservation_consumes_cooldown_once(self):
        dedup=AlertDeduplicator()
        with dedup.reserve(self.p) as slot:
            self.assertIsNotNone(slot)
            slot.commit()
            with dedup.reserve(self.p) as second:self.assertIsNone(second)
        self.assertFalse(dedup.should_alert(self.p))

    def test_concurrent_reservation_cannot_alert_same_key(self):
        dedup=AlertDeduplicator();entered=threading.Event();release=threading.Event();seen=[]
        def first():
            with dedup.reserve(self.p) as slot:
                seen.append(slot is not None);entered.set();release.wait(3)
                if slot:slot.commit()
        worker=threading.Thread(target=first);worker.start()
        self.assertTrue(entered.wait(3))
        try:
            with dedup.reserve(self.p) as slot:self.assertIsNone(slot)
        finally:release.set();worker.join(3)
        self.assertEqual(seen,[True])

    def test_alert_controls_reject_boolean_and_overflow_cooldown(self):
        for value in [True,1e308]:
            with self.subTest(value=value),self.assertRaises(ValueError):AlertDeduplicator(value)

    def test_alert_metadata_is_validated_before_reservation(self):
        for name,tf,direction in [('', 'M1','BULLISH'),('x','BAD','BULLISH'),('x','M1','BAD')]:
            p=SimpleNamespace(name=name,timeframe=tf,direction=SimpleNamespace(value=direction))
            with self.subTest(name=name,tf=tf,direction=direction),self.assertRaises(ValueError):
                AlertDeduplicator().should_alert(p)

    def test_optional_sound_failure_does_not_abort_alert(self):
        with patch.object(alerts,'console_alert'),patch.object(alerts,'log_signal'),\
             patch.object(alerts,'beep',side_effect=OSError('device missing')),\
             patch.object(alerts,'desktop_notify') as desktop:
            alerts.fire_alert(self.p,sound=True,desktop=True)
            desktop.assert_called_once()

    def test_optional_desktop_failure_does_not_abort_alert(self):
        with patch.object(alerts,'console_alert'),patch.object(alerts,'log_signal'),\
             patch.object(alerts,'desktop_notify',side_effect=OSError('toast missing')):
            alerts.fire_alert(self.p,sound=False,desktop=True)

    def test_scanner_does_not_double_log_one_alert(self):
        loop=next(n for n in ast.walk(scanner_tree()) if isinstance(n,ast.FunctionDef) and n.name=='_loop')
        calls=[n for n in ast.walk(loop) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)]
        self.assertNotIn('log_signal',[n.func.id for n in calls])

    def test_native_precision_executable_entry_is_preserved(self):
        p=pattern();p.entry=62000.003;p.stop_loss=62000.001;p.take_profit=62000.009
        live,decision=qualify_live_pattern(p,bid=62000.003,ask=62000.0031,as_of=datetime.now(timezone.utc))
        self.assertTrue(decision['accepted']);self.assertEqual(live.entry,62000.0031)
        self.assertEqual(live._lifecycle['executable_entry'],live.entry)
        self.assertLess(live.stop_loss,live.entry)

    def test_requalification_cannot_creep_away_from_original_entry(self):
        live,_=qualify_live_pattern(self.p,bid=100.18,ask=100.19,as_of=datetime.now(timezone.utc))
        self.assertIsNotNone(live)
        second,decision=qualify_live_pattern(live,bid=100.37,ask=100.38,as_of=datetime.now(timezone.utc))
        self.assertIsNone(second);self.assertEqual(decision['status'],'MISSED')

    def test_duplicate_open_signal_is_not_new_admission(self):
        sid=self.signal();guard=PortfolioRiskGuard(self.ledger)
        first,decision=guard.admit_paper_trade(sid,'BTCUSD',self.p,self.plan)
        self.assertIsNotNone(first);self.assertTrue(decision.allowed)
        second,decision=guard.admit_paper_trade(sid,'BTCUSD',self.p,self.plan)
        self.assertIsNone(second);self.assertFalse(decision.allowed)
        self.assertEqual(len(self.ledger.open_trades()),1)

    def test_closed_signal_cannot_be_readmitted_as_existing_trade_id(self):
        sid=self.signal();guard=PortfolioRiskGuard(self.ledger)
        first,_=guard.admit_paper_trade(sid,'BTCUSD',self.p,self.plan)
        self.ledger.close_trade(first,'WIN',104,4,'TARGET')
        second,decision=guard.admit_paper_trade(sid,'BTCUSD',self.p,self.plan)
        self.assertIsNone(second);self.assertFalse(decision.allowed)
        self.assertEqual(len(self.ledger.open_trades()),0)

    def test_equivalent_timestamp_offsets_have_same_signal_identity(self):
        shifted=copy.copy(self.p);shifted.timestamp=self.p.timestamp.astimezone(timezone(timedelta(hours=5)))
        self.assertEqual(TradeLedger.make_signal_id('BTCUSD',self.p),TradeLedger.make_signal_id('BTCUSD',shifted))

    def test_invalid_signal_identity_is_rejected_before_sql(self):
        for timestamp,tf,name in [(datetime.now(),'M1','x'),(self.p.timestamp,'BAD','x'),(self.p.timestamp,'M1','')]:
            bad=copy.copy(self.p);bad.timestamp=timestamp;bad.timeframe=tf;bad.name=name
            with self.subTest(timestamp=timestamp,tf=tf,name=name),self.assertRaises(ValueError):
                self.ledger.record_signal('BTCUSD',bad,self.plan,{})

    def test_plan_side_and_symbol_cannot_disagree_with_ledger_identity(self):
        sid=self.signal()
        for changes in [dict(side='SELL'),dict(symbol='OTHER')]:
            bad=copy.copy(self.plan);bad.__dict__.update(changes)
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                self.ledger.open_paper_trade(sid,'BTCUSD',self.p,bad)

    def account_plan_probe(self,latest):
        acc=dict(equity=10000,login=1,server='demo',currency='USD')
        spy=MagicMock(side_effect=lambda p,**kwargs: SimpleNamespace(approved=kwargs['equity']>=9800,equity=kwargs['equity']))
        obj=SimpleNamespace(_account=acc,_account_identity=None,
            feed=SimpleNamespace(symbol='BTCUSD',get_account=MagicMock(return_value=latest),get_symbol_spec=lambda:{}),
            risk=SimpleNamespace(build_plan=spy),health=SimpleNamespace(max_tick_age=30))
        bind_method(obj,'_refresh_account');bind_method(obj,'_build_current_plan')
        loop=next(n for n in ast.walk(scanner_tree()) if isinstance(n,ast.FunctionDef) and n.name=='_loop')
        assignment=copy.deepcopy(next(n for n in ast.walk(loop) if isinstance(n,ast.Assign)
            and any(isinstance(target,ast.Name) and target.id=='plan' for target in n.targets)))
        env=dict(self=obj,p=self.p,tick={'spread':.1,'bid':100,'ask':100.1,'time':datetime.now(timezone.utc)})
        exec(compile(ast.fix_missing_locations(ast.Module(body=[assignment],type_ignores=[])),'scanner.py','exec'),env)
        return env['plan'],obj

    def test_risk_plan_uses_fresh_account_not_ten_cycle_cache(self):
        plan,obj=self.account_plan_probe(dict(equity=9500,login=1,server='demo',currency='USD'))
        self.assertFalse(plan.approved);self.assertEqual(plan.equity,9500)
        obj.feed.get_account.assert_called_once()

    def test_missing_account_does_not_fall_back_to_old_equity(self):
        plan,_=self.account_plan_probe({})
        self.assertFalse(plan.approved);self.assertEqual(plan.equity,0)

    def test_account_switch_is_blocked_within_active_scanner(self):
        with self.assertRaisesRegex(ValueError,'account'):
            self.account_plan_probe(dict(equity=20000,login=2,server='other',currency='USD'))

    def test_native_account_snapshot_rejects_nonfinite_values(self):
        fake=FakeMT5();module=load_feed(fake)
        account=SimpleNamespace(balance=10000,equity=math.nan,margin=0,margin_free=10000,profit=0,
                                leverage=10,currency='USD',server='demo',login=1)
        fake.account_info=lambda:account
        feed=module.MT5Feed('BTCUSD',retries=1);feed._connected=True;feed._symbol_ok=True
        self.assertEqual(feed.get_account(),{})

    def test_native_negative_equity_is_preserved_not_invented_as_positive(self):
        fake=FakeMT5();module=load_feed(fake)
        fake.account_info=lambda:SimpleNamespace(balance=10,equity=-5,margin=1,margin_free=-6,profit=-15,
                                                leverage=10,currency='USD',server='demo',login=1)
        feed=module.MT5Feed('BTCUSD',retries=1);feed._connected=True;feed._symbol_ok=True
        self.assertEqual(feed.get_account()['equity'],-5)

    def test_final_entry_gate_runs_after_sqlite_reservation(self):
        sid=self.signal();guard=PortfolioRiskGuard(self.ledger);seen=[]
        def entry_check():
            seen.append(self.ledger.db.in_transaction)
            return {'accepted':False,'reason':'entry window expired'}
        tid,decision=guard.admit_paper_trade(sid,'BTCUSD',self.p,self.plan,entry_check=entry_check)
        self.assertIsNone(tid);self.assertFalse(decision.allowed);self.assertEqual(seen,[True])
        self.assertEqual(len(self.ledger.open_trades()),0)

    def test_final_quote_and_entry_window_are_rechecked(self):
        obj=SimpleNamespace(health=SimpleNamespace(max_tick_age=30))
        self.assertTrue(bind_method(obj,'_final_entry_check'))
        p=copy.copy(self.p);p.timestamp=datetime.now(timezone.utc)-timedelta(minutes=1,seconds=20)
        result=obj._final_entry_check(p,dict(bid=100,ask=100.1,time=datetime.now(timezone.utc)))
        self.assertFalse(result['accepted'])
        result=obj._final_entry_check(self.p,dict(bid=100,ask=100.1,time=datetime.now(timezone.utc)-timedelta(seconds=31)))
        self.assertFalse(result['accepted'])

    def test_feed_failure_threshold_reconnects_and_clears_cached_account(self):
        obj=SimpleNamespace(_scan_errors=9,_account={'equity':10000},health=SimpleNamespace(error=MagicMock()),
                            feed=SimpleNamespace(disconnect=MagicMock(),connect=MagicMock(return_value=True)))
        self.assertTrue(bind_method(obj,'_handle_scan_failure'))
        with redirect_stdout(io.StringIO()): recovered=obj._handle_scan_failure('stale tick')
        self.assertTrue(recovered);obj.feed.disconnect.assert_called_once();obj.feed.connect.assert_called_once()
        self.assertEqual(obj._account,{});self.assertEqual(obj._scan_errors,0)

    def test_scanner_cycle_duration_uses_monotonic_clock(self):
        loop=next(n for n in ast.walk(scanner_tree()) if isinstance(n,ast.FunctionDef) and n.name=='_loop')
        self.assertNotIn('time.time()',[ast.unparse(n) for n in ast.walk(loop) if isinstance(n,ast.Call)])

    def test_integrity_reader_rejects_exponent_overflow_json(self):
        path=Path(self.tmp.name)/'latest_probe.json';path.write_text('{"score":1e309}')
        result=verify_runtime_json(Path(self.tmp.name))
        self.assertFalse(result['ok'])

    def test_api_packet_rejects_nonfinite_and_nonobject_json(self):
        with patch.object(server,'DATA_DIR',Path(self.tmp.name)),server.app.test_client() as client:
            for payload in ['{"ready":true,"score":NaN}','{"ready":true,"score":1e309}','[]']:
                (Path(self.tmp.name)/'latest_radar.json').write_text(payload)
                result=client.get('/api/radar').get_json()
                self.assertIsInstance(result,dict);self.assertFalse(result['ready'])

    def test_backtest_results_do_not_fall_back_to_disk_while_running(self):
        path=Path(self.tmp.name)/'results.json';path.write_text('{"trades":99}')
        state=dict(server.bt_state);self.addCleanup(lambda:server.bt_state.update(state))
        with patch.object(server,'RESULTS_FILE',path),server.app.test_client() as client:
            server.bt_state.update(running=True,results=None,step='scanning',error='')
            response=client.get('/api/backtest/results');result=response.get_json()
            self.assertNotIn('trades',result);self.assertFalse(result['ready'])

    def test_backtest_failure_does_not_serve_previous_disk_results(self):
        path=Path(self.tmp.name)/'results.json';path.write_text('{"trades":99}')
        state=dict(server.bt_state);self.addCleanup(lambda:server.bt_state.update(state))
        with patch.object(server,'RESULTS_FILE',path),server.app.test_client() as client:
            server.bt_state.update(running=False,results=None,step='error',error='current run failed')
            result=client.get('/api/backtest/results').get_json()
            self.assertNotIn('trades',result);self.assertFalse(result['ready'])

    def test_backtest_thread_start_failure_resets_running_state(self):
        state=dict(server.bt_state);self.addCleanup(lambda:server.bt_state.update(state))
        server.bt_state.update(running=False,results=None,step='idle',error='')
        with patch.object(server,'MT5_AVAILABLE',True),patch.object(server.threading.Thread,'start',side_effect=RuntimeError('no thread')),\
             server.app.test_client() as client:
            response=client.post('/api/backtest/run')
            self.assertEqual(response.status_code,503)
            self.assertFalse(server.bt_state['running'])


    def test_utc_signal_hash_preserves_existing_identity(self):
        import hashlib
        raw = "|".join(map(str, ('BTCUSD', self.p.timeframe, self.p.timestamp, self.p.name, self.p.signal)))
        self.assertEqual(self.ledger.make_signal_id('BTCUSD', self.p), hashlib.sha256(raw.encode()).hexdigest())

    def test_exception_releases_alert_reservation(self):
        dedup = AlertDeduplicator()
        with self.assertRaises(RuntimeError):
            with dedup.reserve(self.p):
                raise RuntimeError('gate failed')
        with dedup.reserve(self.p) as slot:
            self.assertIsNotNone(slot)

    def test_valid_final_gate_admits_exactly_once(self):
        sid=self.signal(); guard=PortfolioRiskGuard(self.ledger)
        tid,decision=guard.admit_paper_trade(sid,'BTCUSD',self.p,self.plan,
            entry_check=lambda:{'accepted':True})
        self.assertIsNotNone(tid);self.assertTrue(decision.allowed)
        tid,decision=guard.admit_paper_trade(sid,'BTCUSD',self.p,self.plan,
            entry_check=lambda:{'accepted':True})
        self.assertIsNone(tid);self.assertFalse(decision.allowed)

    def test_final_gate_rejects_nonboolean_decision_and_rolls_back(self):
        sid=self.signal(); guard=PortfolioRiskGuard(self.ledger)
        with self.assertRaises(ValueError):
            guard.admit_paper_trade(sid,'BTCUSD',self.p,self.plan,
                entry_check=lambda:{'accepted':'false'})
        self.assertFalse(self.ledger.db.in_transaction)
        self.assertEqual(self.ledger.open_trades(),[])

    def test_all_runtime_packet_routes_reject_exponent_overflow(self):
        routes={'intelligence':'intelligence','radar':'radar','candle-matrix':'candle_matrix',
            'fib-fvg':'fib_fvg','fib-fvg/events':'fib_fvg_events',
            'fib-fvg/research':'fib_fvg_research','smc-price-action':'smc_price_action','ma-rsi':'ma_rsi'}
        with patch.object(server,'DATA_DIR',Path(self.tmp.name)),server.app.test_client() as client:
            for route,filename in routes.items():
                with self.subTest(route=route):
                    (Path(self.tmp.name)/f'latest_{filename}.json').write_text('{"ready":true,"nested":{"x":1e309}}')
                    self.assertFalse(client.get('/api/'+route).get_json()['ready'])

    def test_idle_api_labels_persisted_previous_result(self):
        path=Path(self.tmp.name)/'results.json';path.write_text('{"trades":99}')
        state=dict(server.bt_state);self.addCleanup(lambda:server.bt_state.update(state))
        with patch.object(server,'RESULTS_FILE',path),server.app.test_client() as client:
            server.bt_state.update(running=False,results=None,step='idle',error='')
            result=client.get('/api/backtest/results').get_json()
            self.assertTrue(result['ready']);self.assertEqual(result['result_source'],'persisted_previous_run')

    def test_strict_reader_bounds_bytes_and_keeps_valid_numbers(self):
        from runtime_utils import strict_json_read,strict_json_loads
        path=Path(self.tmp.name)/'packet.json';path.write_text('{"x":1234}')
        with self.assertRaises(ValueError):strict_json_read(path,max_bytes=5)
        self.assertEqual(strict_json_read(path),{'x':1234})
        with self.assertRaises(ValueError):strict_json_loads('{"x":'+('9'*400)+'}')

    def test_legacy_audit_row_rejects_exponent_overflow(self):
        from audit_log import AuditLogger
        result,_=AuditLogger._verify_lines(['{"legacy":1e309}'])
        self.assertFalse(result['ok'])

    def test_calibration_reader_rejects_nonfinite_extra_metadata(self):
        from calibration import BinnedCalibrator
        path=Path(self.tmp.name)/'calibration.json'
        BinnedCalibrator().fit([]).save(path)
        data=path.read_text().rstrip();path.write_text(data[:-1]+',"unused":1e309}')
        with self.assertRaises(ValueError):BinnedCalibrator.load(path)

    def test_frontend_pending_results_are_not_rendered(self):
        source=Path('backtest.html').read_text()
        self.assertIn("if(!r.ok||d?.ready!==true)throw",source)
        self.assertIn("if(r.ok&&d?.running===true)",source)
        self.assertIn("'Saved previous run: '",source)
