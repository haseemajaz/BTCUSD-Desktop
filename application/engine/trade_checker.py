"""Continuous paper checker: isolate corrupt records and preserve valid monitoring."""
from datetime import datetime, timezone, timedelta
import math
from runtime_utils import aware_utc, finite_number
from trade_ledger import validate_paper_record


class TradeChecker:
    def __init__(self, ledger, expiry_hours=24):
        self._expiry_duration(expiry_hours)
        self.ledger = ledger
        self.expiry_hours = float(expiry_hours)

    @staticmethod
    def _expiry_duration(hours):
        if not finite_number(hours) or hours <= 0:
            raise ValueError("Paper-trade expiry must be finite real and positive")
        try:
            duration = timedelta(hours=float(hours))
            if duration <= timedelta(0):
                raise ValueError("Expiry is below timestamp precision")
            return duration
        except (ValueError, OverflowError) as exc:
            raise ValueError("Paper-trade expiry exceeds supported duration precision/range") from exc

    def check_tick(self, tick, checked_at=None):
        expiry = self._expiry_duration(self.expiry_hours)
        when = aware_utc(datetime.now(timezone.utc) if checked_at is None else checked_at, "Trade-check time")
        if not isinstance(tick, dict) or not all(finite_number(tick.get(k)) for k in ("bid", "ask")):
            raise ValueError("Tick bid/ask must contain numeric values, not booleans or strings")
        bid, ask = float(tick["bid"]), float(tick["ask"])
        if bid <= 0 or ask < bid:
            raise ValueError("Tick bid/ask is invalid")
        events = []
        for trade in self.ledger.open_trades():
            price = bid if trade["side"] == "BUY" else ask
            try:
                events.extend(self._check_trade(trade, price, when, expiry))
            except (ValueError, TypeError, OverflowError) as exc:
                # Quarantine this record, not healthy trades. I/O/SQLite failures
                # still propagate; do not hide database/storage failure as bad data.
                if self.ledger.close_trade(trade["id"], "ERROR", price, 0,
                    f"Invalid stored paper evidence: {str(exc)[:240]}", checked_at=when):
                    events.append((trade["id"], "ERROR"))
        return events

    def _check_trade(self, trade, price, when, expiry=None):
        expiry = self._expiry_duration(self.expiry_hours) if expiry is None else expiry
        entry, stop, target, old_mfe, old_mae, opened = validate_paper_record(trade)
        if not self.ledger.can_check_trade(trade["id"], when):
            return []  # Older observations are not evidence of record corruption.
        side = trade["side"]
        risk = abs(entry-stop)
        favorable = ((price-entry) if side == "BUY" else (entry-price)) / risk
        if not math.isfinite(favorable):
            raise ValueError("Derived paper return is non-finite")
        mfe, mae = max(old_mfe, favorable, 0), max(old_mae, -favorable, 0)
        if (side == "BUY" and price <= stop) or (side == "SELL" and price >= stop):
            status, exit_price, pnl, action = "LOSS", price, favorable, "STOP"
        elif (side == "BUY" and price >= target) or (side == "SELL" and price <= target):
            status, exit_price, pnl, action = "WIN", target, abs(target-entry)/risk, "TARGET"
        elif when-opened >= expiry:
            status, exit_price, pnl, action = "EXPIRED", price, favorable, "EXPIRED"
        else:
            if not self.ledger.update_check(trade["id"], price, mfe, mae, "MONITOR", checked_at=when):
                return []
            events = []
            for threshold, label, text in (
                (1, "BREAKEVEN_ELIGIBLE", "Price reached +1R; review stop according to fixed policy"),
                (2, "PARTIAL_2R_ELIGIBLE", "Price reached +2R; review partial-exit policy")):
                if mfe >= threshold and self.ledger.add_event_once(trade["id"], label, text):
                    events.append((trade["id"], label))
            return events + [(trade["id"], "MONITOR")]
        if self.ledger.close_trade(trade["id"], status, exit_price, pnl, action, checked_at=when):
            return [(trade["id"], action)]
        return []
