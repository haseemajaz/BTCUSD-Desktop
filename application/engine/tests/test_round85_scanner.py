"""Round 85 Bundle 5: scanner second tranche.

Baseline (Round 84 extraction): scanner.py 87.9%, 67 missed — almost
all inside _loop's post-scan pipeline, which Round 80's full-cycle
test drove only with an empty signal map. These variants start from
the Round 80 harness's successful cycle and vary one branch at a
time: status printers, watchlist/candle/zone audit rows, publication
expiry, the full alert pipeline (vote block, drift quarantine, news
block, portfolio block, admission block, happy publication), the
health-snapshot arm, the dashboard update, and the loop's three
exception arms. Timestamps are built per test (the Round 81 lesson:
import-time anchors age past freshness gates in long runs).
"""
import io
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

from patterns import Direction, Pattern, PatternType
from test_round80_scanner import StopLoop, frame, native, ok_collect


def run_loop(obj):
    with redirect_stdout(io.StringIO()):
        with unittest.TestCase().assertRaises(StopLoop):
            obj._loop()


def full_cycle(extra=None, frames=None):
    frames = frames or {"M1": frame(60), "H1": frame(60)}
    env, obj = native({"collect_live_histories": ok_collect(frames),
                       **(extra or {})})
    return env, obj


def graded_pattern(grade="A"):
    # The timestamp is the confirmation candle's OPEN: at M1 it must be
    # at least one period old to count as closed, yet still fresh.
    p = Pattern("Engulfing probe", PatternType.SMC, Direction.BULLISH,
                85, "M1", datetime.now(timezone.utc) - timedelta(seconds=70),
                100.0, 97.0, 108.0, "probe", setup_atr=1.0)
    p._grade = grade
    # partition_live_signals only keeps patterns whose entry policy is
    # CONFIRMED_MARKET; detectors mark that explicitly.
    p.entry_mode = "CONFIRMED_MARKET"
    return p


def with_signal(obj, pattern):
    obj.sf.process = MagicMock(return_value=(
        {"M1": [pattern]}, {"bias": "NEUTRAL", "strength": 0},
        {"name": "range"}, False, ""))
    return obj


def publication_ready(obj):
    """Stubs for the path past the vote gate."""
    obj.drift = NS(evaluate=MagicMock(
        return_value=NS(quarantined=False, reason="")))
    obj._build_current_plan = lambda p, tick: NS(
        approved=True, to_dict=lambda: {"plan": 1})
    obj.portfolio_risk = NS(
        evaluate=MagicMock(return_value=NS(allowed=True, reason="")),
        admit_paper_trade=MagicMock(
            return_value=(7, NS(reason=""))))
    obj.ledger.record_signal = MagicMock(return_value="sig-1")
    return obj


class StatusAndAuditRowTests(unittest.TestCase):
    def test_status_printers_and_checker_actions(self):
        env, obj = full_cycle()
        obj.cfg["public_data_status_every"] = 1
        obj.cfg["intelligence_status_every"] = 1
        obj.checker = NS(check_tick=MagicMock(
            return_value=[("9", "CLOSE")]))
        run_loop(obj)
        self.assertEqual(obj._public_status_counter, 0)
        self.assertEqual(obj._intelligence_status_counter, 0)

    def test_watchlist_candle_and_zone_audit_rows(self):
        env, obj = full_cycle({
            "partition_entry_candidates": MagicMock(
                side_effect=lambda raw: (raw, [{"status": "PENDING",
                                                "name": "w"}])),
            "filter_signal_map": MagicMock(
                side_effect=lambda matrix, filtered: (
                    filtered, [{"pattern": "c"}])),
            "update_zone_tracker": MagicMock(return_value={
                "latest_events": {"events": [{
                    "event": "formed", "timeframe": "M1",
                    "direction": "BULLISH", "low": 1, "high": 2}]}}),
        })
        run_loop(obj)
        kinds = [c.args[0] for c in obj.audit.write.call_args_list]
        self.assertIn("entry_lifecycle_block", kinds)
        self.assertIn("candle_matrix_block", kinds)
        self.assertIn("fib_fvg_zone_event", kinds)

    def test_health_snapshot_arm_and_dash_update(self):
        env, obj = full_cycle()
        obj._health_counter = 59
        obj.dash = NS(update=MagicMock())
        run_loop(obj)
        self.assertEqual(obj._health_counter, 0)
        obj.dash.update.assert_called_once()
        kinds = [c.args[0] for c in obj.audit.write.call_args_list]
        self.assertIn("health_snapshot", kinds)


class PublicationExpiryTests(unittest.TestCase):
    def test_quote_ages_out_before_publication(self):
        calls = {"n": 0}

        def validate(tick, **kwargs):
            calls["n"] += 1
            return {"accepted": calls["n"] == 1, "reason": "aged"}

        env, obj = full_cycle({"validate_live_quote": validate})
        run_loop(obj)
        self.assertIn("Quote expired", obj.health.data_issue or "")


class AlertPipelineTests(unittest.TestCase):
    def cycle_with(self, pattern, extra=None):
        env, obj = full_cycle(extra)
        return env, with_signal(obj, pattern)

    def test_vote_block(self):
        env, obj = self.cycle_with(graded_pattern())
        run_loop(obj)
        kinds = [c.args[0] for c in obj.audit.write.call_args_list]
        self.assertIn("vote_block", kinds)

    def test_grade_c_is_not_alerted(self):
        env, obj = self.cycle_with(graded_pattern("C"))
        run_loop(obj)
        kinds = [c.args[0] for c in obj.audit.write.call_args_list]
        self.assertNotIn("vote_block", kinds)

    def test_shutdown_breaks_alert_loop(self):
        env, obj = self.cycle_with(graded_pattern())
        obj._shutdown_requested = True
        run_loop(obj)
        kinds = [c.args[0] for c in obj.audit.write.call_args_list]
        self.assertNotIn("vote_block", kinds)

    def test_reserve_slot_none_skips(self):
        env, obj = self.cycle_with(graded_pattern())
        slot_ctx = MagicMock()
        slot_ctx.__enter__ = MagicMock(return_value=None)
        slot_ctx.__exit__ = MagicMock(return_value=False)
        obj.dedup = NS(reserve=MagicMock(return_value=slot_ctx))
        run_loop(obj)
        kinds = [c.args[0] for c in obj.audit.write.call_args_list]
        self.assertNotIn("vote_block", kinds)

    def vote_pass_env(self):
        return {"vote": MagicMock(return_value=NS(side="BUY",
                                                  reason="ok"))}

    def test_drift_quarantine_blocks(self):
        env, obj = self.cycle_with(graded_pattern(),
                                   extra=self.vote_pass_env())
        publication_ready(obj)
        obj.drift.evaluate = MagicMock(return_value=NS(
            quarantined=True, reason="decayed"))
        run_loop(obj)
        kinds = [c.args[0] for c in obj.audit.write.call_args_list]
        self.assertIn("drift_quarantine", kinds)

    def test_news_block(self):
        env, obj = self.cycle_with(graded_pattern(),
                                   extra=self.vote_pass_env())
        publication_ready(obj)
        obj.news = NS(evaluate=MagicMock(return_value=NS(
            blocked=True, reason="CPI", minutes_to_event=12)))
        run_loop(obj)
        kinds = [c.args[0] for c in obj.audit.write.call_args_list]
        self.assertIn("news_block", kinds)

    def test_portfolio_block(self):
        env, obj = self.cycle_with(graded_pattern(),
                                   extra=self.vote_pass_env())
        publication_ready(obj)
        obj.portfolio_risk.evaluate = MagicMock(
            return_value=NS(allowed=False, reason="exposure"))
        run_loop(obj)
        obj.portfolio_risk.admit_paper_trade.assert_not_called()

    def test_admission_block(self):
        env, obj = self.cycle_with(graded_pattern(),
                                   extra=self.vote_pass_env())
        publication_ready(obj)
        obj.portfolio_risk.admit_paper_trade = MagicMock(
            return_value=(None, NS(reason="cap reached")))
        run_loop(obj)
        env["fire_alert"].assert_not_called()

    def test_full_publication_fires_alert(self):
        env, obj = self.cycle_with(graded_pattern(),
                                   extra=self.vote_pass_env())
        publication_ready(obj)
        run_loop(obj)
        env["fire_alert"].assert_called_once()
        kinds = [c.args[0] for c in obj.audit.write.call_args_list]
        self.assertIn("paper_admission", kinds)


class LoopExceptionArmTests(unittest.TestCase):
    def test_keyboard_interrupt_shuts_down(self):
        env, obj = full_cycle()
        obj.feed.get_tick = MagicMock(side_effect=KeyboardInterrupt)
        with redirect_stdout(io.StringIO()):
            obj._loop()
        self.assertFalse(obj._running)

    def test_value_error_marks_validation_failure(self):
        env, obj = full_cycle({
            "build_intelligence": MagicMock(
                side_effect=ValueError("bad packet"))})
        run_loop(obj)
        self.assertIn("Validation failure", obj.health.data_issue or "")

    def test_generic_exception_counts_scan_failure(self):
        env, obj = full_cycle({
            "build_intelligence": MagicMock(
                side_effect=RuntimeError("boom"))})
        run_loop(obj)
        self.assertEqual(obj._scan_errors, 1)


if __name__ == "__main__":
    unittest.main()
