"""
mt5_feed.py — Robust MT5 data feed with auto-reconnect.
"""

import MetaTrader5 as mt5
import pandas as pd
import numpy as np
from datetime import datetime, timezone
import math
import threading
from functools import wraps
from runtime_utils import finite_number
from logutil import get_logger

log = get_logger(__name__)
import time


TIMEFRAME_MAP = {
    "M1":  mt5.TIMEFRAME_M1,
    "M5":  mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15,
    "M30": mt5.TIMEFRAME_M30,
    "H1":  mt5.TIMEFRAME_H1,
    "H4":  mt5.TIMEFRAME_H4,
    "D1":  mt5.TIMEFRAME_D1,
    "W1":  mt5.TIMEFRAME_W1,
}

# Common MetaTrader broker aliases for Bitcoin CFDs.
BTCUSD_ALIASES = [
    "BTCUSD", "BTCUSDm", "BTCUSD.", "BTCUSD+", "BTC/USD",
    "BITCOIN", "Bitcoin", "BTCUSD.a", "BTCUSD.pro", "BTCUSD-ECN",
]


def _serialized_feed_call(method):
    """Keep cooperating native reads inside the shared lease/lifecycle lock."""
    @wraps(method)
    def call(self, *args, **kwargs):
        with MT5Feed._connection_lock:
            return method(self, *args, **kwargs)
    return call


class MT5Feed:
    _connection_lock = threading.RLock()
    _connection_users = 0
    _connection_generation = 0

    def __init__(self, symbol: str = "BTCUSD", retries: int = 5):
        if (
            not isinstance(symbol, str) or not symbol.strip()
            or not isinstance(retries, int)
            or isinstance(retries, bool)
            or retries < 1
        ):
            raise ValueError("MT5 symbol and retry count must be valid")
        self.symbol      = symbol.strip()
        self.requested_symbol = self.symbol
        self.retries     = retries
        self._connected  = False
        self._symbol_ok  = False
        self._symbol_generation = None
        # Round 77: negative cache for failed symbol resolution.
        self._symbol_failed_at = 0.0
        self._symbol_failed_generation = None
        self.last_error_count = 0
        self._symbol_revision = 0

    # ── Connection ───────────────────────────────────────────
    def _release_connection_locked(self):
        """Release this lease once, before a fallible native shutdown."""
        owned = self._connected
        self._connected = False
        self._symbol_ok = False
        if owned:
            MT5Feed._connection_users = max(0, MT5Feed._connection_users - 1)
        return owned and MT5Feed._connection_users == 0

    @staticmethod
    def _cleanup_after_connect_failure(error):
        if MT5Feed._connection_users:
            return  # Never close another cooperating feed's native session.
        try:
            mt5.shutdown()
        except BaseException as cleanup:
            try:
                text = str(cleanup)[:240]
            except BaseException:
                text = '<unavailable cleanup error message>'
            try:
                error.add_note('MT5 connect cleanup failed: ' + type(cleanup).__name__ + ': ' + text)
            except BaseException:
                pass  # Original connection failure must remain primary.

    def connect(self) -> bool:
        # All derived feed classes share the same native IPC lease registry.
        with MT5Feed._connection_lock:
            info = mt5.terminal_info() if self._connected or MT5Feed._connection_users else None
            if self._connected and info is not None:
                return True
            self._symbol_ok = False
            for attempt in range(1, self.retries + 1):
                acquired = False
                attempted_native = False
                try:
                    if info is None:
                        attempted_native = True
                        # Even failed initialization may change native IPC state.
                        # Peer readiness is valid only within one generation.
                        MT5Feed._connection_generation += 1
                        if not mt5.initialize():
                            err = mt5.last_error()
                            log.info(f"[MT5] Init attempt {attempt}/{self.retries} failed: {err}")
                            time.sleep(2)
                            continue
                        info = mt5.terminal_info()
                        if info is None:
                            raise RuntimeError('MT5 initialized but terminal metadata is unavailable')
                    if not self._connected:
                        MT5Feed._connection_users += 1
                        self._connected = True
                        acquired = True
                    acct = mt5.account_info()
                    log.info(f"[MT5] Terminal: {info.company}  Build {info.build}")
                    if acct:
                        # Round 76: never print account identifiers or balance
                        # into logs — session.log is persistent and is the file
                        # users are told to share for diagnosis. Mode and
                        # currency are enough to confirm the connection.
                        mode = {0: "DEMO", 1: "CONTEST", 2: "REAL"}.get(
                            getattr(acct, "trade_mode", None), "UNKNOWN")
                        log.info(f"[MT5] Account : connected ({mode}, {acct.currency})")
                    resolved = self._resolve_symbol()
                    if resolved:
                        if resolved != self.symbol:
                            self._symbol_revision += 1
                        self.symbol = resolved
                        self._symbol_ok = True
                        self._symbol_generation = MT5Feed._connection_generation
                        log.info(f"[MT5] Symbol   : {self.symbol} — ready")
                    else:
                        log.info(f"[MT5] WARNING  : {self.requested_symbol} not available yet")
                        log.info('[MT5] Check the exact requested contract in Market Watch')
                    return True  # Terminal lease, not current quote/trade approval.
                except BaseException as error:
                    if acquired:
                        self._release_connection_locked()
                    if attempted_native and MT5Feed._connection_users == 0:
                        self._cleanup_after_connect_failure(error)
                    raise
        log.info(f"[MT5] Could not connect after {self.retries} attempts")
        return False

    def _resolve_symbol(self) -> str | None:
        """Generic BTCUSD discovers aliases; explicit contracts stay pinned."""
        candidates = [self.symbol if self.requested_symbol == "BTCUSD" else self.requested_symbol]
        if self.requested_symbol == 'BTCUSD':
            candidates += [a for a in BTCUSD_ALIASES if a not in candidates]
        for sym in candidates:
            if mt5.symbol_select(sym, True) is not True:
                continue
            time.sleep(0.1)
            if self._decode_tick(mt5.symbol_info_tick(sym), sym):
                return sym
        return None

    NEGATIVE_CACHE_SECONDS = 5.0

    def ensure_symbol(self) -> bool:
        """Re-attempt resolution without changing an explicit instrument."""
        with MT5Feed._connection_lock:
            if (self._symbol_ok
                and self._symbol_generation == MT5Feed._connection_generation):
                return True
            # Round 77: when the symbol is genuinely unavailable, every
            # get_tick/get_ohlcv used to re-run the full alias scan
            # (up to 11 symbol_select + 0.1s sleep rounds) — ~1.1s of
            # sleeps per data call, per cycle, indefinitely. A failed
            # resolution is now cached for a few seconds, keyed to the
            # connection generation so a reconnect rescans at once.
            if (self._symbol_failed_generation == MT5Feed._connection_generation
                    and time.monotonic() - self._symbol_failed_at
                    < self.NEGATIVE_CACHE_SECONDS):
                return False
            self._symbol_ok = False
            resolved = self._resolve_symbol()
            if not resolved:
                self._symbol_failed_at = time.monotonic()
                self._symbol_failed_generation = MT5Feed._connection_generation
            if resolved:
                if resolved != self.symbol:
                    self._symbol_revision += 1
                self.symbol = resolved
                self._symbol_ok = True
                self._symbol_generation = MT5Feed._connection_generation
                log.info(f"[MT5] Symbol now available: {self.symbol}")
            return self._symbol_ok

    def snapshot_identity(self):
        """Observed in-process data identity; no native call or connectivity claim."""
        with MT5Feed._connection_lock:
            return (MT5Feed._connection_generation, self._symbol_revision, self.symbol)

    def disconnect(self):
        with MT5Feed._connection_lock:
            if self._release_connection_locked():
                mt5.shutdown()

    def ensure_connected(self) -> bool:
        with MT5Feed._connection_lock:
            if not self._connected:
                if not self.connect():return False
            info = mt5.terminal_info()
            if info is None:
                log.info('[MT5] Lost connection — reconnecting...')
                self._symbol_ok = False
                if not self.connect():return False
                info = mt5.terminal_info()
                return info is not None and getattr(info, 'connected', None) is True
            # A valid IPC handle is not a broker-server connection. Retain the
            # lease during a server outage; never read an old tick as live.
            if getattr(info, 'connected', None) is not True:
                self._symbol_ok = False
                return False
            return True

    def transport_status(self):
        """Read broker transport without initializing, shutting down or resolving."""
        with MT5Feed._connection_lock:
            if not self._connected:return False
            info = mt5.terminal_info()
            return info is not None and getattr(info, 'connected', None) is True

    # ── Data methods ─────────────────────────────────────────

    def _price_digits(self, symbol=None):
        """Missing/malformed native precision is unavailable, not a guessed 2."""
        info = mt5.symbol_info(self.symbol if symbol is None else symbol)
        digits = getattr(info, "digits", None)
        return digits if isinstance(digits, int) and not isinstance(digits, bool) and 0 <= digits <= 10 else None

    def _decode_tick(self, tick, symbol=None):
        try:
            raw = (tick.bid, tick.ask, tick.time)
            if not all(finite_number(value) for value in raw):
                return {}
            bid, ask, timestamp = map(float, raw)
            if bid <= 0 or ask < bid or timestamp <= 0:
                return {}
            observed = datetime.fromtimestamp(timestamp, tz=timezone.utc)
            digits = self._price_digits(symbol)
            if digits is None:
                return {}
            bid, ask = round(bid, digits), round(ask, digits)
            if bid <= 0 or ask <= 0 or ask < bid:
                return {}
            spread = ask - bid
            mid = round(bid + spread / 2, digits)  # Avoid overflowing bid + ask.
            if not all(math.isfinite(value) for value in (bid, ask, mid, spread)) or not bid <= mid <= ask:
                return {}
            return {"bid":bid, "ask":ask, "mid":mid, "spread":spread, "time":observed}
        except (AttributeError, TypeError, ValueError, OverflowError, OSError):
            return {}

    @_serialized_feed_call
    def get_tick(self) -> dict:
        if not self.ensure_connected() or not self.ensure_symbol():
            return {}
        decoded = self._decode_tick(mt5.symbol_info_tick(self.symbol))
        if not decoded:
            self._symbol_ok = False
        return decoded

    def _note_last_error(self, context: str) -> None:
        """Record the native MT5 error code instead of swallowing it.

        Round 77: get_ohlcv failures vanished into callers' broad
        excepts; the code is now counted on the feed and logged.
        """
        try:
            err = mt5.last_error()
        except Exception:
            err = None
        self.last_error_count += 1
        log.info(f"[MT5] {context}: last_error={err} (#{self.last_error_count})")

    @_serialized_feed_call
    def get_ohlcv(
        self, tf: str, bars: int = 500, closed_only: bool = True
    ) -> pd.DataFrame | None:
        if (
            not isinstance(tf, str) or tf not in TIMEFRAME_MAP
            or not isinstance(bars, int) or isinstance(bars, bool)
            or not 1 <= bars <= 100_000
            or not isinstance(closed_only, bool)
        ):
            return None
        if not self.ensure_connected():
            return None
        if not self.ensure_symbol():
            return None
        timeframe = TIMEFRAME_MAP[tf]
        # MT5 position 0 is the currently-forming candle.  Strategy decisions
        # use closed candles by default to match the historical engine.
        start_pos = 1 if closed_only else 0
        rates = mt5.copy_rates_from_pos(
            self.symbol, timeframe, start_pos, bars
        )
        if rates is None or len(rates) == 0:
            # A failed/uncertain reselect cannot authorize cached history.
            # Clear readiness before the fallible call, including interruption.
            self._symbol_ok = False
            if mt5.symbol_select(self.symbol, True) is not True:
                return None
            self._symbol_ok = True
            self._symbol_generation = MT5Feed._connection_generation
            time.sleep(0.3)
            rates = mt5.copy_rates_from_pos(
                self.symbol, timeframe, start_pos, bars
            )
            if rates is None or len(rates) == 0:
                self._note_last_error(f"copy_rates {tf} returned no data after reselect")
                return None
        df = pd.DataFrame(rates)
        required = {"time", "open", "high", "low", "close", "tick_volume"}
        if not required.issubset(df.columns):
            return None
        # MT5 epoch timestamps are UTC.  Preserve that fact in the index so
        # session calculations, lifecycle age checks, and exports cannot drift
        # with the Windows machine's local timezone.
        raw_columns = ("time", "open", "high", "low", "close", "tick_volume")
        if not all(df[name].map(finite_number).all() for name in raw_columns):
            return None
        try:
            df["time"] = pd.to_datetime(df["time"], unit="s", utc=True, errors="coerce")
        except (TypeError, ValueError, OverflowError, OSError):
            return None
        # Explicit assignment keeps the same columns/index without relying on
        # pandas' deprecated in-place DataFrame APIs.
        df = df.set_index("time")
        df = df.rename(columns={
            "open":        "Open",
            "high":        "High",
            "low":         "Low",
            "close":       "Close",
            "tick_volume": "Volume",
        })
        columns = ["Open", "High", "Low", "Close", "Volume"]
        values = df[columns].apply(pd.to_numeric, errors="coerce")
        if (
            values.empty
            or not np.isfinite(values.to_numpy(dtype=float)).all()
            or not df.index.is_monotonic_increasing
            or df.index.has_duplicates
            or df.index.hasnans
        ):
            return None
        if (
            (values[["Open", "High", "Low", "Close"]] <= 0).any().any()
            or (values["Volume"] < 0).any()
            or (
                values["High"]
                < values[["Open", "Close"]].max(axis=1)
            ).any()
            or (
                values["Low"]
                > values[["Open", "Close"]].min(axis=1)
            ).any()
            or (values["High"] < values["Low"]).any()
        ):
            return None
        return values

    @_serialized_feed_call
    def get_account(self) -> dict:
        if not self.ensure_connected():
            return {}
        acc = mt5.account_info()
        if acc is None:
            return {}
        try:
            values = {"balance": acc.balance, "equity": acc.equity, "margin": acc.margin,
                      "free_margin": acc.margin_free, "profit": acc.profit, "leverage": acc.leverage}
            if not all(finite_number(value) for value in values.values()):
                return {}
            if (not isinstance(acc.login, int) or isinstance(acc.login, bool) or acc.login < 1
                or not isinstance(acc.server, str) or not acc.server.strip()
                or not isinstance(acc.currency, str) or not acc.currency.strip()):
                return {}
            return {**values, "currency": acc.currency, "server": acc.server, "login": acc.login,
                    "received_utc": datetime.now(timezone.utc).isoformat()}
        except (AttributeError, TypeError, ValueError, OverflowError):
            return {}

    @_serialized_feed_call
    def get_symbol_spec(self) -> dict:
        """Return broker-native sizing fields; no trading operation is performed."""
        if not self.ensure_connected() or not self.ensure_symbol():
            return {}
        info = mt5.symbol_info(self.symbol)
        if info is None:
            return {}
        try:
            names = ("trade_tick_size", "trade_tick_value", "trade_tick_value_loss",
                     "volume_min", "volume_max", "volume_step")
            values = {name: getattr(info, name) for name in names}
            digits = getattr(info, "digits", None)
            if (not isinstance(digits, int) or isinstance(digits, bool) or not 0 <= digits <= 10
                or not all(finite_number(value) for value in values.values())):
                return {}
            if (values["trade_tick_size"] <= 0 or values["volume_min"] <= 0
                or values["volume_step"] <= 0 or values["volume_max"] < values["volume_min"]
                or values["trade_tick_value"] < 0 or values["trade_tick_value_loss"] < 0
                or max(values["trade_tick_value"], values["trade_tick_value_loss"]) <= 0):
                return {}
            return {**{name: float(value) for name, value in values.items()}, "digits":digits}
        except (AttributeError, TypeError, ValueError, OverflowError):
            return {}
