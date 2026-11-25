"""Real process regression coverage; spawn works on Windows as well as Linux."""
import json
import multiprocessing as mp
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from audit_log import AuditLogger
from risk_manager import RiskConfig, RiskManager

# Round 82 hardening: results are collected AFTER join_workers has
# confirmed every worker exited 0, so this budget only waits for
# the spawn queue's feeder delivery, never for work. Under heavy
# machine contention that flush lagged past the old 5s and failed
# green workers (R81 pre-aged run); 20s matches the join budget.
# No assertion depends on this value.
RESULT_TIMEOUT = 20


class SlowAuditLogger(AuditLogger):
    def _read_last_hash(self):
        result = super()._read_last_hash()
        time.sleep(.015)
        return result


def write_events(path, barrier, worker):
    logger = SlowAuditLogger(path)
    barrier.wait(timeout=15)
    for i in range(10):
        logger.write('process-regression', {'worker': worker, 'sequence': i})


class SlowRiskManager(RiskManager):
    def _update_day_anchor(self, equity):
        # Widen the load-to-save race. With a process lock, the next caller
        # cannot load an absent/stale anchor while this operation is active.
        time.sleep(.1)
        super()._update_day_anchor(equity)


def build_anchor(path, barrier, queue, equity):
    manager = SlowRiskManager(RiskConfig(), path)
    p = SimpleNamespace(signal='BUY', _grade='A', entry=100, stop_loss=99, take_profit=103, rr=3)
    spec = {'trade_tick_size': 1, 'trade_tick_value_loss': 1,
            'volume_min': .01, 'volume_max': 100, 'volume_step': .01}
    barrier.wait(timeout=15)
    plan = manager.build_plan(p, symbol='BTCUSD', equity=equity, spread=0, symbol_spec=spec)
    queue.put((equity, plan.approved, plan.reason, manager._day_start_equity))


class ProcessLockTests(unittest.TestCase):
    def join_workers(self, workers):
        for worker in workers:
            worker.join(20)
            if worker.is_alive():
                worker.terminate()
                worker.join()
                self.fail('Process lock timed out')
            self.assertEqual(worker.exitcode, 0)

    def test_audit_hash_chain_serializes_four_processes(self):
        ctx = mp.get_context('spawn')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'events.jsonl'
            barrier = ctx.Barrier(4)
            workers = [ctx.Process(target=write_events, args=(path, barrier, i)) for i in range(4)]
            for worker in workers:
                worker.start()
            self.join_workers(workers)
            result = AuditLogger(path).verify_chain()
            self.assertTrue(result['ok'], result)
            self.assertEqual(result['checked'], 40)

    def test_daily_anchor_is_not_overwritten_by_stale_process(self):
        ctx = mp.get_context('spawn')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'risk.json'
            # Both managers must preserve the already committed daily anchor.
            from datetime import datetime, timezone
            path.write_text(json.dumps({'day': datetime.now(timezone.utc).date().isoformat(),
                                        'day_start_equity': 10000}))
            barrier = ctx.Barrier(2)
            queue = ctx.Queue()
            workers = [ctx.Process(target=build_anchor, args=(path, barrier, queue, equity))
                       for equity in [10000, 8000]]
            for worker in workers:
                worker.start()
            self.join_workers(workers)
            results = [queue.get(timeout=RESULT_TIMEOUT) for _ in workers]
            queue.close()
            self.assertEqual(json.loads(path.read_text())['day_start_equity'], 10000)
            self.assertFalse(next(approved for equity, approved, _, _ in results if equity == 8000))

    def test_first_anchor_wins_concurrent_initialization(self):
        ctx = mp.get_context('spawn')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'risk.json'
            barrier = ctx.Barrier(4)
            queue = ctx.Queue()
            workers = [ctx.Process(target=build_anchor, args=(path, barrier, queue, equity))
                       for equity in [10000, 8000, 7000, 6000]]
            for worker in workers:
                worker.start()
            self.join_workers(workers)
            results = [queue.get(timeout=RESULT_TIMEOUT) for _ in workers]
            queue.close()
            anchor = json.loads(path.read_text())['day_start_equity']
            for equity, approved, reason, observed_anchor in results:
                self.assertEqual(observed_anchor, anchor)
                if equity < anchor * .98:
                    self.assertFalse(approved, (anchor, equity, reason))

    def test_lock_acquisition_failure_never_appends_unlocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'events.jsonl'
            logger = AuditLogger(path)
            with patch('audit_log.process_file_lock', side_effect=OSError('lock denied')):
                with self.assertRaises(OSError):
                    logger.write('test', {})
            self.assertFalse(path.exists())

    def test_risk_lock_failure_cannot_publish_approved_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = RiskManager(RiskConfig(), Path(tmp)/'risk.json')
            p = SimpleNamespace(signal='BUY', _grade='A', entry=100, stop_loss=99, take_profit=103, rr=3)
            with patch('risk_manager.process_file_lock', side_effect=OSError('lock denied')):
                with self.assertRaises(OSError):
                    manager.build_plan(p, symbol='BTCUSD', equity=10000, spread=0, symbol_spec={})
            self.assertFalse(manager.state_path.exists())
