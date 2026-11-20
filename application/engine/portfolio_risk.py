"""Persistent account-level paper risk limits layered above trade sizing."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import math
from runtime_utils import aware_utc, finite_number
from trade_ledger import validate_paper_record


@dataclass(frozen=True)
class PortfolioRiskConfig:
    max_open_risk_pct: float = 1.0
    max_weekly_loss_pct: float = 4.0
    max_consecutive_losses: int = 3
    loss_cooldown_hours: float = 2.0
    max_trades_per_session: int = 2
    max_open_trades: int = 2


@dataclass(frozen=True)
class PortfolioDecision:
    allowed: bool
    reason: str
    open_risk_pct: float
    weekly_pnl_pct: float
    consecutive_losses: int
    session_trades: int


def session_name(when):
    hour = aware_utc(when, "Portfolio session time").hour
    if 0 <= hour < 7:
        return "ASIA"
    if 7 <= hour < 12:
        return "LONDON"
    if 12 <= hour < 21:
        return "NEW_YORK"
    return "OFF_HOURS"


class PortfolioRiskGuard:
    def __init__(self, ledger, config=None):
        self.ledger = ledger
        self.config = PortfolioRiskConfig() if config is None else config

    def evaluate(self, plan, now=None):
        cfg = self.config
        def blocked(reason):
            return PortfolioDecision(False, reason, 0.0, 0.0, 0, 0)
        try:
            now = aware_utc(datetime.now(timezone.utc) if now is None else now,
                            "Portfolio evaluation time")
        except ValueError as exc:
            return blocked(str(exc))
        try:
            numeric_limits = (cfg.max_open_risk_pct, cfg.max_weekly_loss_pct, cfg.loss_cooldown_hours)
            count_limits = (cfg.max_consecutive_losses, cfg.max_trades_per_session, cfg.max_open_trades)
            if (not all(finite_number(x) and x >= 0 for x in numeric_limits)
                    or not all(isinstance(x, int) and finite_number(x) and x >= 1 for x in count_limits)
                    or cfg.max_open_risk_pct <= 0 or cfg.max_weekly_loss_pct <= 0):
                return blocked("Portfolio risk configuration is invalid")
            cooldown = timedelta(hours=float(cfg.loss_cooldown_hours))
            if cfg.loss_cooldown_hours > 0 and cooldown <= timedelta(0):
                return blocked("Portfolio cooldown is below supported duration precision")
        except (AttributeError, TypeError, ValueError, OverflowError):
            return blocked("Portfolio risk configuration is invalid or duration is unrepresentable")
        risk_pct = getattr(plan, "risk_pct", None)
        if not finite_number(risk_pct) or risk_pct <= 0:
            return blocked("Trade-plan risk percentage is invalid")
        if getattr(plan, "approved", False) is not True:
            return blocked("Individual trade risk plan is blocked")

        monday = (now - timedelta(days=now.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0)
        with self.ledger._lock:
            # Per-row validation is intentional: SUM() ignores NULL and can
            # conceal negative risk offsets or contradictory outcome signs.
            rows = self.ledger.db.execute(
                "SELECT * FROM trades"
            ).fetchall()
        open_count, session_trades = 0, 0
        open_risks, weekly_returns, completed = [], [], []
        try:
            for row in rows:
                status = row["status"]
                if status not in {"OPEN", "WIN", "LOSS", "EXPIRED"}:
                    raise ValueError("Unknown or ERROR trade requires reconciliation")
                validate_paper_record(row, as_of=now)
                stored_risk = float(row["risk_pct"])
                if not math.isfinite(stored_risk) or stored_risk <= 0:
                    raise ValueError("Trade risk must be finite and positive")
                opened = aware_utc(datetime.fromisoformat(row["opened_utc"]), "Stored open timestamp")
                if opened > now:
                    raise ValueError("Stored open timestamp is in the future")
                if opened.date() == now.date() and session_name(opened) == session_name(now):
                    session_trades += 1
                if status == "OPEN":
                    if row["closed_utc"] is not None or row["pnl_r"] is not None:
                        raise ValueError("Open trade contains a completed outcome")
                    open_count += 1
                    open_risks.append(stored_risk)
                    continue
                closed = aware_utc(datetime.fromisoformat(row["closed_utc"]), "Stored loss/close timestamp")
                if closed < opened or closed > now:
                    raise ValueError("Stored close timestamp is outside the trade chronology")
                pnl_r = float(row["pnl_r"])
                if (not math.isfinite(pnl_r)
                    or (status == "WIN" and pnl_r <= 0)
                    or (status == "LOSS" and pnl_r >= 0)):
                    raise ValueError("Completed trade status and R are invalid")
                completed.append((closed, row["id"], pnl_r))
                if monday <= closed <= now:
                    value = pnl_r * stored_risk
                    if not math.isfinite(value):
                        raise ValueError("Realized portfolio return is non-finite")
                    weekly_returns.append(value)
            open_risk = math.fsum(open_risks)
            weekly_pnl = math.fsum(weekly_returns)
            if not math.isfinite(open_risk) or not math.isfinite(weekly_pnl):
                raise ValueError("Portfolio aggregates are non-finite")
        except (TypeError, ValueError, OverflowError) as exc:
            return blocked(f"Stored portfolio risk data is invalid: {exc}")

        completed.sort(reverse=True)
        consecutive = 0
        for _, _, pnl_r in completed:
            if pnl_r >= 0:
                break
            consecutive += 1
        def decision(allowed, reason):
            return PortfolioDecision(allowed, reason, round(open_risk, 4),
                round(weekly_pnl, 4), consecutive, session_trades)
        if open_count >= cfg.max_open_trades:
            return decision(False, f"Maximum {cfg.max_open_trades} open trades reached")
        if open_risk + risk_pct > cfg.max_open_risk_pct:
            return decision(False, f"Open risk would exceed {cfg.max_open_risk_pct:.2f}%")
        if weekly_pnl <= -cfg.max_weekly_loss_pct:
            return decision(False, f"Weekly loss limit {cfg.max_weekly_loss_pct:.2f}% reached")
        if session_trades >= cfg.max_trades_per_session:
            return decision(False, f"Maximum {cfg.max_trades_per_session} trades in {session_name(now)}")
        if consecutive >= cfg.max_consecutive_losses and completed:
            if now-completed[0][0] < cooldown:
                return decision(False, f"{consecutive} losses: cooldown active")
        return decision(True, "Portfolio risk limits passed")

    def admit_paper_trade(self, signal_id, symbol, pattern, plan, *, entry_check=None):
        """Recheck risk and insert under one SQLite write reservation.

        Unlike evaluate(), this is an admission operation. It serializes
        writers even when they use different ledger connections/processes.
        The signal must already have been recorded and committed.
        """
        with self.ledger._lock:
            db = self.ledger.db
            if db.in_transaction:
                raise RuntimeError("Paper admission requires a standalone transaction")
            db.execute("BEGIN IMMEDIATE")
            try:
                decision = self.evaluate(plan)
                trade_id = None
                if decision.allowed and entry_check is not None:
                    entry = entry_check()  # After write-lock acquisition and risk evaluation.
                    if not isinstance(entry, dict) or not isinstance(entry.get("accepted"), bool):
                        raise ValueError("Final entry check must return an actual boolean decision")
                    if not entry["accepted"]:
                        decision = replace(decision, allowed=False,
                            reason="Final entry gate: " + str(entry.get("reason", "blocked")))
                if decision.allowed:
                    trade_id = self.ledger.open_paper_trade(signal_id, symbol, pattern, plan)
                    if trade_id is None:
                        decision = replace(decision, allowed=False,
                                           reason="Signal already tracked; no new paper admission")
                db.commit()
                return trade_id, decision
            except BaseException as primary:
                try:
                    db.rollback()
                except BaseException as cleanup:
                    try:
                        primary.add_note("Paper admission rollback failed: " + type(cleanup).__name__)
                    except BaseException:
                        pass
                raise
