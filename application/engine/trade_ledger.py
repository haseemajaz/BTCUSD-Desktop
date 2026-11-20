"""SQLite record of candles, candle logic, signals, paper trades, and checks."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from runtime_utils import resolve_project_path, aware_utc, finite_number
import sqlite3
import threading
import uuid
from contextlib import contextmanager

from candle_logic import candle_features
from signal_lifecycle import TIMEFRAME_SECONDS


SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS candles (
  id INTEGER PRIMARY KEY,
  symbol TEXT NOT NULL, timeframe TEXT NOT NULL,
  open_time TEXT NOT NULL, close_time TEXT NOT NULL,
  open REAL, high REAL, low REAL, close REAL, volume REAL,
  body REAL, range REAL, upper_wick REAL, lower_wick REAL,
  bullish INTEGER, recorded_utc TEXT NOT NULL,
  UNIQUE(symbol, timeframe, open_time)
);
CREATE TABLE IF NOT EXISTS candle_logic (
  candle_id INTEGER NOT NULL, logic_name TEXT NOT NULL,
  matched INTEGER NOT NULL, score REAL, reason TEXT,
  PRIMARY KEY(candle_id, logic_name),
  FOREIGN KEY(candle_id) REFERENCES candles(id)
);
CREATE TABLE IF NOT EXISTS candle_observations (
  id INTEGER PRIMARY KEY, candle_id INTEGER NOT NULL,
  content_hash TEXT NOT NULL, observed_utc TEXT NOT NULL,
  evidence_json TEXT NOT NULL,
  UNIQUE(candle_id, content_hash),
  FOREIGN KEY(candle_id) REFERENCES candles(id)
);
CREATE TABLE IF NOT EXISTS signals (
  signal_id TEXT PRIMARY KEY, created_utc TEXT NOT NULL,
  data_time TEXT, symbol TEXT, timeframe TEXT, pattern TEXT,
  side TEXT, confidence REAL, grade TEXT,
  entry REAL, stop_loss REAL, take_profit REAL,
  approved INTEGER, reason TEXT, context_json TEXT
);
CREATE TABLE IF NOT EXISTS trades (
  id INTEGER PRIMARY KEY, signal_id TEXT UNIQUE NOT NULL,
  status TEXT NOT NULL, side TEXT NOT NULL, symbol TEXT NOT NULL,
  timeframe TEXT, pattern TEXT, opened_utc TEXT NOT NULL,
  entry REAL, stop_loss REAL, take_profit REAL, lots REAL,
  risk_amount REAL, risk_pct REAL, session TEXT,
  current_price REAL, mfe_r REAL DEFAULT 0, mae_r REAL DEFAULT 0,
  closed_utc TEXT, exit_price REAL, pnl_r REAL, close_reason TEXT,
  FOREIGN KEY(signal_id) REFERENCES signals(signal_id)
);
CREATE TABLE IF NOT EXISTS trade_checks (
  id INTEGER PRIMARY KEY, trade_id INTEGER NOT NULL,
  checked_utc TEXT NOT NULL, price REAL, mfe_r REAL, mae_r REAL,
  action TEXT, details TEXT,
  FOREIGN KEY(trade_id) REFERENCES trades(id)
);
CREATE TABLE IF NOT EXISTS trade_events (
  trade_id INTEGER NOT NULL, event_type TEXT NOT NULL,
  created_utc TEXT NOT NULL, details TEXT,
  PRIMARY KEY(trade_id, event_type),
  FOREIGN KEY(trade_id) REFERENCES trades(id)
);
CREATE INDEX IF NOT EXISTS idx_trades_status ON trades(status);
CREATE INDEX IF NOT EXISTS idx_candles_tf_time ON candles(timeframe, open_time);
"""


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def _validate_trade_id(value):
    # SQLite accepts bool/float/text aliases for rowid; never coerce a target.
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 2**63-1:
        raise ValueError("Trade ID must be a positive SQLite-range integer")


def _validate_text(value, label, *, nonblank=False):
    if not isinstance(value, str) or (nonblank and not value.strip()):
        raise ValueError(f"{label} must be {'nonblank ' if nonblank else ''}text")


def validate_paper_record(row, *, as_of=None):
    """Validate numeric/chronological coherence, not authenticity of stored evidence."""
    try:
        if as_of is not None:
            as_of = aware_utc(as_of, "Paper evaluation time")
        status, side = row["status"], row["side"]
        if status not in {"OPEN", "WIN", "LOSS", "EXPIRED"} or side not in {"BUY", "SELL"}:
            raise ValueError("Unsupported paper status or side")
        keys = ("entry", "stop_loss", "take_profit", "mfe_r", "mae_r")
        if not all(finite_number(row[k]) for k in keys):
            raise ValueError("Paper geometry/excursions must be finite real values")
        entry, stop, target, mfe, mae = (float(row[k]) for k in keys)
        geometry = stop < entry < target if side == "BUY" else target < entry < stop
        if not geometry or min(entry, stop, target) <= 0 or min(mfe, mae) < 0:
            raise ValueError("Paper geometry or excursions are invalid")
        opened = aware_utc(datetime.fromisoformat(row["opened_utc"]), "Stored open timestamp")
        if as_of is not None and opened > as_of:
            raise ValueError("Stored open timestamp is in the future")
        if status == "OPEN":
            if any(row[k] is not None for k in ("closed_utc", "exit_price", "pnl_r")):
                raise ValueError("Open trade contains a completed outcome")
        else:
            closed = aware_utc(datetime.fromisoformat(row["closed_utc"]), "Stored close timestamp")
            if closed < opened or (as_of is not None and closed > as_of):
                raise ValueError("Stored close timestamp is outside trade chronology")
            if not finite_number(row["exit_price"]) or row["exit_price"] <= 0 or not finite_number(row["pnl_r"]):
                raise ValueError("Paper exit and return must be finite")
            pnl = float(row["pnl_r"])
            expected = ((row["exit_price"]-entry) if side == "BUY" else (entry-row["exit_price"])) / abs(entry-stop)
            if (not math.isfinite(expected) or not math.isclose(pnl, expected, rel_tol=1e-9, abs_tol=1e-9)
                or (status == "WIN" and pnl <= 0) or (status == "LOSS" and pnl >= 0)):
                raise ValueError("Paper exit geometry, return and status disagree")
            if mfe + 1e-9 < max(expected, 0) or mae + 1e-9 < max(-expected, 0):
                raise ValueError("Paper terminal excursions omit the realized observation")
        return entry, stop, target, mfe, mae, opened
    except (KeyError, IndexError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"Stored paper record is invalid: {exc}") from exc


class TradeLedger:
    def __init__(self, path="data/super_agent.db"):
        self.path = resolve_project_path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.path, timeout=10.0, check_same_thread=False)
        try:
            self.db.row_factory = sqlite3.Row
            self.db.execute("PRAGMA busy_timeout=10000")
            with self.db:
                self.db.executescript(SCHEMA)
                self._migrate()
        except BaseException as primary:
            # A failed constructor cannot hand connection ownership to a caller.
            try:
                self.db.close()
            except BaseException as cleanup:
                try:
                    primary.add_note("Ledger initialization cleanup failed: " + type(cleanup).__name__)
                except BaseException:
                    pass
            raise

    def _migrate(self):
        columns = {
            row["name"] for row in self.db.execute("PRAGMA table_info(trades)")
        }
        additions = {
            "risk_amount": "REAL", "risk_pct": "REAL", "session": "TEXT",
        }
        for name, sql_type in additions.items():
            if name not in columns:
                self.db.execute(
                    f"ALTER TABLE trades ADD COLUMN {name} {sql_type}"
                )

    @contextmanager
    def _write_transaction(self):
        """Called under _lock; preserve caller ownership with a unique savepoint."""
        nested = self.db.in_transaction
        savepoint = 'ledger_' + uuid.uuid4().hex if nested else None
        self.db.execute('SAVEPOINT ' + savepoint if nested else 'BEGIN IMMEDIATE')
        try:
            yield
            if nested:
                self.db.execute('RELEASE SAVEPOINT ' + savepoint)
            else:
                self.db.commit()
        except BaseException as primary:
            try:
                if self.db.in_transaction:
                    if nested:
                        self.db.execute('ROLLBACK TO SAVEPOINT ' + savepoint)
                        self.db.execute('RELEASE SAVEPOINT ' + savepoint)
                    else:
                        self.db.rollback()
            except BaseException as cleanup:
                try:
                    primary.add_note('Ledger transaction cleanup failed: ' + type(cleanup).__name__)
                except BaseException:
                    pass
            raise

    def close(self):
        with self._lock:
            self.db.close()

    def record_candle(self, symbol, timeframe, open_time, close_time,
                      row, evaluations):
        volume = row.get("Volume", 0)
        if not finite_number(volume) or volume < 0:
            raise ValueError("Candle volume must be finite and non-negative")
        if any(not finite_number(row.get(name)) for name in ("Open", "High", "Low", "Close")):
            raise ValueError("Candle prices must be finite real numbers")
        f = candle_features(row)
        if not isinstance(symbol, str) or not symbol.strip() or timeframe not in TIMEFRAME_SECONDS:
            raise ValueError("Candle identity metadata is invalid")
        opened = aware_utc(open_time, "Candle open time")
        closed = aware_utc(close_time, "Candle close time")
        if (closed - opened).total_seconds() != TIMEFRAME_SECONDS[timeframe]:
            raise ValueError("Candle interval does not match timeframe")
        logic = []
        names = set()
        for x in evaluations:
            if (not isinstance(x.name, str) or not x.name.strip() or x.name in names
                or not isinstance(x.matched, bool) or not finite_number(x.score)
                or not 0 <= x.score <= 1 or not isinstance(x.reason, str)):
                raise ValueError("Candle logic metadata is invalid")
            names.add(x.name)
            logic.append({"name": x.name, "matched": x.matched,
                          "score": float(x.score), "reason": x.reason})
        evidence = json.dumps({"symbol": symbol, "timeframe": timeframe,
            "open_time": str(opened), "close_time": str(closed),
            "features": f, "volume": float(volume),
            "logic": sorted(logic, key=lambda x: x["name"])},
            sort_keys=True, allow_nan=False, separators=(",", ":"))
        content_hash = hashlib.sha256(evidence.encode()).hexdigest()
        with self._lock, self._write_transaction():
            if not self.db.in_transaction:
                self.db.execute("BEGIN IMMEDIATE")
            inserted = self.db.execute("""
              INSERT OR IGNORE INTO candles
              (symbol,timeframe,open_time,close_time,open,high,low,close,volume,
               body,range,upper_wick,lower_wick,bullish,recorded_utc)
              VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                symbol, timeframe, str(opened), str(closed),
                f["open"], f["high"], f["low"], f["close"], volume,
                f["body"], f["range"], f["upper_wick"], f["lower_wick"],
                int(f["bullish"]), utc_now(),
            )).rowcount == 1
            candle_id = self.db.execute(
                "SELECT id FROM candles WHERE symbol=? AND timeframe=? AND open_time=?",
                (symbol, timeframe, str(opened)),
            ).fetchone()["id"]
            # Preserve first-observed candle AND logic. Revisions are additive evidence,
            # never a silent rewrite of the price/logic pair used by earlier signals.
            if inserted:
                self.db.executemany("""
                  INSERT INTO candle_logic
                  (candle_id,logic_name,matched,score,reason) VALUES (?,?,?,?,?)
                """, [(candle_id, x["name"], int(x["matched"]), x["score"], x["reason"])
                      for x in logic])
            self.db.execute("""INSERT OR IGNORE INTO candle_observations
                (candle_id,content_hash,observed_utc,evidence_json) VALUES (?,?,?,?)""",
                (candle_id, content_hash, utc_now(), evidence))
        return candle_id

    @staticmethod
    def make_signal_id(symbol, pattern) -> str:
        timestamp = aware_utc(pattern.timestamp, "Signal timestamp")
        if (not isinstance(symbol, str) or not symbol.strip()
            or pattern.timeframe not in TIMEFRAME_SECONDS
            or not isinstance(pattern.name, str) or not pattern.name.strip()
            or pattern.signal not in {"BUY", "SELL"}):
            raise ValueError("Signal identity metadata is invalid")
        # str(UTC datetime) preserves existing UTC IDs while canonicalizing offsets.
        raw = "|".join(map(str, (symbol, pattern.timeframe, timestamp, pattern.name, pattern.signal)))
        return hashlib.sha256(raw.encode()).hexdigest()

    def record_signal(self, symbol, pattern, plan, context):
        if not isinstance(getattr(plan, "approved", None), bool):
            raise ValueError("Signal approval must be an actual boolean")
        if not all(finite_number(getattr(pattern, key, None))
                   for key in ("confidence", "entry", "stop_loss", "take_profit")):
            raise ValueError("Signal values must be finite real numbers, not booleans")
        try:
            confidence = float(pattern.confidence)
            entry, stop, target = map(float, (
                pattern.entry, pattern.stop_loss, pattern.take_profit,
            ))
            side = str(pattern.signal)
        except (AttributeError, TypeError, ValueError) as exc:
            raise ValueError("Signal record is malformed") from exc
        if (
            side not in {"BUY", "SELL"}
            or not math.isfinite(confidence) or not 0 <= confidence <= 100
            or not all(math.isfinite(value) and value > 0
                       for value in (entry, stop, target))
            or (side == "BUY" and not stop < entry < target)
            or (side == "SELL" and not target < entry < stop)
        ):
            raise ValueError("Signal record has invalid geometry or score")
        context_json = json.dumps(
            context, default=str, allow_nan=False
        )
        signal_id = self.make_signal_id(symbol, pattern)
        with self._lock, self._write_transaction():
            self.db.execute("""
              INSERT OR IGNORE INTO signals
              (signal_id,created_utc,data_time,symbol,timeframe,pattern,side,
               confidence,grade,entry,stop_loss,take_profit,approved,reason,context_json)
              VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                signal_id, utc_now(), str(aware_utc(pattern.timestamp, "Signal timestamp")), symbol,
                pattern.timeframe, pattern.name, pattern.signal,
                confidence, getattr(pattern, "_grade", "?"),
                entry, stop, target, int(plan.approved), plan.reason,
                context_json,
            ))
        return signal_id

    def open_paper_trade(self, signal_id, symbol, pattern, plan):
        if not isinstance(getattr(plan, "approved", None), bool):
            raise ValueError("Paper approval must be an actual boolean")
        if not plan.approved:
            return None
        if not all(finite_number(getattr(plan, key, None)) for key in (
            "entry", "stop_loss", "take_profit", "lots", "risk_amount", "risk_pct")):
            raise ValueError("Paper plan values are invalid: require finite real numbers, not booleans")
        try:
            entry, stop, target, lots, risk_amount, risk_pct = map(float, (
                plan.entry, plan.stop_loss, plan.take_profit, plan.lots,
                plan.risk_amount, plan.risk_pct,
            ))
            side = str(pattern.signal)
        except (AttributeError, TypeError, ValueError) as exc:
            raise ValueError("Approved paper-trade plan is malformed") from exc
        if (
            side not in {"BUY", "SELL"}
            or not all(math.isfinite(value)
                       for value in (entry, stop, target, lots,
                                     risk_amount, risk_pct))
            or min(entry, stop, target, lots, risk_amount, risk_pct) <= 0
            or (side == "BUY" and not stop < entry < target)
            or (side == "SELL" and not target < entry < stop)
        ):
            raise ValueError("Approved paper-trade plan is invalid")
        if (getattr(plan, "side", side) != side or getattr(plan, "symbol", symbol) != symbol):
            raise ValueError("Approved plan identity disagrees with signal side or symbol")
        pattern_prices = tuple(getattr(pattern, key, None) for key in ("entry", "stop_loss", "take_profit"))
        if (not all(finite_number(value) for value in pattern_prices)
                or tuple(map(float, pattern_prices)) != (entry, stop, target)):
            raise ValueError("Paper plan price geometry disagrees with its signal pattern")
        expected_id = self.make_signal_id(symbol, pattern)
        if signal_id != expected_id:
            raise ValueError("Paper trade signal identity mismatch")
        with self._lock, self._write_transaction():
            stored = self.db.execute("SELECT * FROM signals WHERE signal_id=?", (signal_id,)).fetchone()
            expected = (symbol, pattern.timeframe, pattern.name, side,
                        str(aware_utc(pattern.timestamp, "Signal timestamp")))
            if stored is None or tuple(stored[k] for k in ("symbol", "timeframe", "pattern", "side", "data_time")) != expected:
                raise ValueError("Paper trade requires a matching stored signal identity")
            stored_prices = tuple(stored[key] for key in ("entry", "stop_loss", "take_profit"))
            if (not all(finite_number(value) for value in stored_prices)
                    or tuple(map(float, stored_prices)) != (entry, stop, target)):
                raise ValueError("Paper trade requires matching stored signal price geometry")
            opened = aware_utc(datetime.fromisoformat(utc_now()), "Paper opening time")
            if aware_utc(pattern.timestamp, "Signal timestamp") > opened:
                raise ValueError("Paper opening cannot precede signal data time")
            try:
                recorded = aware_utc(datetime.fromisoformat(stored["created_utc"]), "Stored signal recording time")
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("Stored signal recording chronology is invalid") from exc
            if recorded > opened:
                raise ValueError("Paper opening cannot precede signal recording time")
            hour = opened.hour
            session = (
                "ASIA" if hour < 7 else "LONDON" if hour < 12
                else "NEW_YORK" if hour < 21 else "OFF_HOURS"
            )
            cur = self.db.execute("""
              INSERT OR IGNORE INTO trades
              (signal_id,status,side,symbol,timeframe,pattern,opened_utc,
               entry,stop_loss,take_profit,lots,risk_amount,risk_pct,session,
               current_price)
              VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                signal_id, "OPEN", pattern.signal, symbol, pattern.timeframe,
                pattern.name, opened.isoformat(), entry, stop,
                target, lots, risk_amount, risk_pct,
                session, entry,
            ))
            if cur.rowcount != 1:
                return None  # Existing OPEN or closed rows are not new admissions.
            trade_id = cur.lastrowid
        return trade_id

    def open_trades(self):
        with self._lock:
            return self.db.execute(
                "SELECT * FROM trades WHERE status='OPEN' ORDER BY id"
            ).fetchall()

    def _accept_check_time(self, trade, when):
        """Run under the ledger lock; reject out-of-order observations."""
        opened = aware_utc(datetime.fromisoformat(trade["opened_utc"]), "Stored open time")
        if when < opened:
            return False
        last = self.db.execute(
            "SELECT checked_utc FROM trade_checks WHERE trade_id=? ORDER BY id DESC LIMIT 1",
            (trade["id"],),
        ).fetchone()
        if last:
            try:
                last_time = aware_utc(datetime.fromisoformat(last["checked_utc"]), "Stored check time")
            except (TypeError, ValueError) as exc:
                raise ValueError("Stored paper-check timestamp is invalid") from exc
            if last_time < opened:
                raise ValueError("Stored paper check precedes trade opening")
            if when < last_time:
                return False
        return True

    def can_check_trade(self, trade_id, when):
        _validate_trade_id(trade_id)
        when = aware_utc(when, "Trade-check time")
        with self._lock:
            trade = self.db.execute("SELECT * FROM trades WHERE id=? AND status='OPEN'", (trade_id,)).fetchone()
            if trade is None:
                return False
            validate_paper_record(trade)
            return self._accept_check_time(trade, when)

    def update_check(self, trade_id, price, mfe_r, mae_r, action, details="", *, checked_at=None):
        _validate_trade_id(trade_id)
        _validate_text(action, "Trade-check action", nonblank=True)
        _validate_text(details, "Trade-check details")
        if not all(finite_number(value) for value in (price, mfe_r, mae_r)):
            raise ValueError("Trade-check values must be finite real numbers, not booleans")
        price, mfe_r, mae_r = map(float, (price, mfe_r, mae_r))
        when = aware_utc(datetime.now(timezone.utc) if checked_at is None else checked_at,
                         "Trade-check time")
        if (
            not math.isfinite(price) or price <= 0
            or not math.isfinite(mfe_r) or mfe_r < 0
            or not math.isfinite(mae_r) or mae_r < 0
        ):
            raise ValueError("Trade-check values must be finite and valid")
        with self._lock, self._write_transaction():
            if not self.db.in_transaction:
                self.db.execute("BEGIN IMMEDIATE")
            trade = self.db.execute("SELECT * FROM trades WHERE id=? AND status='OPEN'", (trade_id,)).fetchone()
            if trade is None:
                return False
            entry, stop, _, old_mfe, old_mae, _ = validate_paper_record(trade)
            if not self._accept_check_time(trade, when):
                return False
            observed_r = ((price-entry) if trade["side"] == "BUY" else (entry-price)) / abs(entry-stop)
            if not math.isfinite(observed_r):
                raise ValueError("Derived paper-check return is non-finite")
            # Own the lower bound implied by this supplied observation; caller
            # aggregates may describe additional observations, but cannot omit it.
            mfe_r = max(mfe_r, old_mfe, observed_r, 0)
            mae_r = max(mae_r, old_mae, -observed_r, 0)
            self.db.execute("UPDATE trades SET current_price=?,mfe_r=?,mae_r=? WHERE id=?",
                            (price, mfe_r, mae_r, trade_id))
            self.db.execute("""
              INSERT INTO trade_checks
              (trade_id,checked_utc,price,mfe_r,mae_r,action,details)
              VALUES (?,?,?,?,?,?,?)
            """, (trade_id, when.isoformat(), price, mfe_r, mae_r, action, details))
        return True

    def close_trade(self, trade_id, status, exit_price, pnl_r, reason, *, checked_at=None):
        _validate_trade_id(trade_id)
        _validate_text(status, "Paper-trade close status", nonblank=True)
        _validate_text(reason, "Paper-trade close reason", nonblank=True)
        status = status.upper()
        if not all(finite_number(value) for value in (exit_price, pnl_r)):
            raise ValueError("Paper-trade close values must be finite real numbers, not booleans")
        exit_price, pnl_r = float(exit_price), float(pnl_r)
        when = aware_utc(datetime.now(timezone.utc) if checked_at is None else checked_at,
                         "Trade-close time")
        if status not in {"WIN", "LOSS", "EXPIRED", "ERROR"}:
            raise ValueError("Unsupported paper-trade close status")
        if not math.isfinite(exit_price) or exit_price <= 0 or not math.isfinite(pnl_r):
            raise ValueError("Paper-trade close values must be finite and valid")
        if (status == "WIN" and pnl_r <= 0) or (status == "LOSS" and pnl_r >= 0):
            raise ValueError("Paper-trade status and R sign disagree")
        with self._lock, self._write_transaction():
            if not self.db.in_transaction:
                self.db.execute("BEGIN IMMEDIATE")
            trade = self.db.execute("SELECT * FROM trades WHERE id=? AND status='OPEN'", (trade_id,)).fetchone()
            if trade is None:
                return False
            if status != "ERROR":
                validate_paper_record(trade)
                if not self._accept_check_time(trade, when):
                    return False
            try:
                mfe, mae = float(trade["mfe_r"] or 0), float(trade["mae_r"] or 0)
            except (TypeError, ValueError):
                if status != "ERROR":
                    raise ValueError("Stored paper-trade excursions are invalid")
                mfe = mae = 0
            if status != "ERROR":
                entry, stop, target = map(float, (trade["entry"], trade["stop_loss"], trade["take_profit"]))
                side = trade["side"]
                valid = (side == "BUY" and stop < entry < target) or (side == "SELL" and target < entry < stop)
                if not valid or not all(math.isfinite(x) and x > 0 for x in (entry, stop, target)):
                    raise ValueError("Stored paper-trade geometry is invalid")
                expected = ((exit_price-entry) if side == "BUY" else (entry-exit_price)) / abs(entry-stop)
                if not math.isfinite(expected) or not math.isclose(pnl_r, expected, rel_tol=1e-9, abs_tol=1e-9):
                    raise ValueError("Paper-trade exit price and R disagree")
                if not all(math.isfinite(x) and x >= 0 for x in (mfe, mae)):
                    raise ValueError("Stored paper-trade excursions are invalid")
                mfe, mae = max(mfe, expected, 0), max(mae, -expected, 0)
            else:
                if pnl_r != 0:
                    raise ValueError("ERROR quarantine must not invent a realized return")
                # Corrupt excursions may be the reason for quarantine.
                mfe = mfe if math.isfinite(mfe) and mfe >= 0 else 0
                mae = mae if math.isfinite(mae) and mae >= 0 else 0
            self.db.execute("""
              UPDATE trades SET status=?,closed_utc=?,exit_price=?,pnl_r=?,
                close_reason=?,current_price=?,mfe_r=?,mae_r=? WHERE id=?
            """, (status, when.isoformat(), exit_price, pnl_r, reason,
                  exit_price, mfe, mae, trade_id))
            self.db.execute("""
              INSERT INTO trade_checks
              (trade_id,checked_utc,price,mfe_r,mae_r,action,details)
              VALUES (?,?,?,?,?,?,?)
            """, (trade_id, when.isoformat(), exit_price, mfe, mae, reason, "Terminal paper-trade observation"))
        return True

    def add_event_once(self, trade_id, event_type, details):
        _validate_trade_id(trade_id)
        _validate_text(event_type, "Trade-event identity", nonblank=True)
        _validate_text(details, "Trade-event details")
        with self._lock, self._write_transaction():
            cur = self.db.execute("""
              INSERT OR IGNORE INTO trade_events
              (trade_id,event_type,created_utc,details)
              SELECT ?,?,?,?
              WHERE EXISTS (
                SELECT 1 FROM trades WHERE id=? AND status='OPEN'
              )
            """, (trade_id, event_type, utc_now(), details, trade_id))
        return cur.rowcount > 0

    def summary(self):
        as_of = datetime.now(timezone.utc)
        with self._lock:
            # Compute return metrics from the exact rows validated below. A
            # second aggregate query can observe replacement/corruption after
            # validation, even while this connection's Python lock is held.
            rows = self.db.execute("SELECT * FROM trades").fetchall()
            status = {}
            values = []
            for row in rows:
                status[row["status"]] = status.get(row["status"], 0) + 1
                if row["status"] not in {"WIN", "LOSS", "EXPIRED"}:
                    continue
                try:
                    validate_paper_record(row, as_of=as_of)
                except ValueError as exc:
                    raise ValueError(f"Stored completed trade result is invalid: {exc}") from exc
                if row["status"] in {"WIN", "LOSS"}:
                    values.append(float(row["pnl_r"]))
            candles = self.db.execute("SELECT COUNT(*) FROM candles").fetchone()[0]
            logic = self.db.execute("SELECT COUNT(*) FROM candle_logic").fetchone()[0]
        try:
            total = math.fsum(values)
        except OverflowError as exc:
            raise ValueError("Stored completed trade results are non-finite") from exc
        avg = total / len(values) if values else 0.0
        if not all(math.isfinite(x) for x in (total, avg)):
            raise ValueError("Stored completed trade results are non-finite")
        return {"trade_status": status, "completed": len(values),
                "total_r": round(total, 4), "expectancy_r": round(avg, 4),
                "candles": candles, "logic_evaluations": logic}
