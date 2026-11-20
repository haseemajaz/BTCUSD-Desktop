import unittest
import tempfile
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from risk_manager import RiskConfig, RiskManager


SPEC = {
    "trade_tick_size": 0.01,
    "trade_tick_value": 0.01,
    "trade_tick_value_loss": 0.01,
    "volume_min": 0.01,
    "volume_max": 100.0,
    "volume_step": 0.01,
}


def pattern(side="BUY", grade="A", entry=100000, stop=99000, target=102000):
    return SimpleNamespace(
        signal=side,
        _grade=grade,
        entry=entry,
        stop_loss=stop,
        take_profit=target,
        rr=abs(target-entry)/abs(entry-stop),
    )


class RiskManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / "risk_state.json"
        self.rm = RiskManager(RiskConfig(risk_pct=0.5), self.state)

    def test_sizes_with_broker_tick_value(self):
        plan = self.rm.build_plan(
            pattern(), symbol="BTCUSD", equity=10_000,
            spread=25.0, symbol_spec=SPEC,
        )
        self.assertTrue(plan.approved)
        self.assertEqual(plan.lots, 0.04)
        self.assertLessEqual(plan.risk_amount, 50.0)
        self.assertLess(plan.cost_adjusted_rr, plan.raw_rr)

    def test_rejects_wrong_side_geometry(self):
        plan = self.rm.build_plan(
            pattern(side="SELL", stop=99000, target=102000),
            symbol="BTCUSD", equity=10_000, spread=25.0, symbol_spec=SPEC,
        )
        self.assertFalse(plan.approved)
        self.assertIn("geometry", plan.reason)

    def test_rejects_minimum_lot_if_it_breaks_budget(self):
        plan = self.rm.build_plan(
            pattern(entry=100000, stop=90000, target=120000),
            symbol="BTCUSD", equity=100, spread=25.0, symbol_spec=SPEC,
        )
        self.assertFalse(plan.approved)
        self.assertIn("Minimum lot", plan.reason)

    def test_rejects_wide_spread(self):
        plan = self.rm.build_plan(
            pattern(), symbol="BTCUSD", equity=10_000,
            spread=200.0, symbol_spec=SPEC,
        )
        self.assertFalse(plan.approved)
        self.assertIn("Spread", plan.reason)

    def test_daily_anchor_persists_across_restart(self):
        self.rm.build_plan(
            pattern(), symbol="BTCUSD", equity=10_000,
            spread=25.0, symbol_spec=SPEC,
        )
        restarted = RiskManager(RiskConfig(
            risk_pct=0.5, max_daily_loss_pct=2.0
        ), self.state)
        plan = restarted.build_plan(
            pattern(), symbol="BTCUSD", equity=9_700,
            spread=25.0, symbol_spec=SPEC,
        )
        self.assertFalse(plan.approved)
        self.assertIn("Daily equity loss", plan.reason)

    def test_invalid_limit_configuration_fails_closed(self):
        manager = RiskManager(
            RiskConfig(max_spread_bps=math.nan), self.state
        )
        plan = manager.build_plan(
            pattern(), symbol="BTCUSD", equity=10_000,
            spread=25.0, symbol_spec=SPEC,
        )
        self.assertFalse(plan.approved)
        self.assertIn("finite", plan.reason)

    def test_corrupt_persisted_state_does_not_reset_daily_limit(self):
        self.state.write_text(json.dumps({
            "day": datetime.now(timezone.utc).date().isoformat(),
            "day_start_equity": math.nan,
        }))
        manager = RiskManager(RiskConfig(), self.state)
        plan = manager.build_plan(
            pattern(), symbol="BTCUSD", equity=10_000,
            spread=25.0, symbol_spec=SPEC,
        )
        self.assertFalse(plan.approved)
        self.assertIn("Risk state", plan.reason)


if __name__ == "__main__":
    unittest.main()