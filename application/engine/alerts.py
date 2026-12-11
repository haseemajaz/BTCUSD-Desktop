"""
alerts.py — Multi-channel alert system.
Handles: console, desktop notification (Windows), sound, log file.
"""

import time
import logging
import math
import threading
from contextlib import contextmanager
from datetime import datetime
from patterns import Pattern, Direction
from runtime_utils import resolve_project_path, finite_number
from signal_lifecycle import TIMEFRAME_SECONDS


# ── Setup log file ──────────────────────────────────────────
LOG_DIR  = resolve_project_path("logs")
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / f"signals_{datetime.now().strftime('%Y%m%d')}.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
    ]
)
signal_logger = logging.getLogger("signals")


# ── Deduplication ───────────────────────────────────────────
class _AlertReservation:
    def __init__(self, owner, key, token):
        self.owner, self.key, self.token = owner, key, token

    def commit(self):
        with self.owner._lock:
            self.owner._validate_tables()
            if self.owner._pending.get(self.key) is not self.token:
                return False
            now = self.owner._validated_clock()
            if self.key in self.owner._seen:
                self.owner._validate_seen(self.owner._seen[self.key], now)
            self.owner._last_clock = now
            self.owner._seen[self.key] = now
            del self.owner._pending[self.key]
            return True


class AlertDeduplicator:
    """Reserve a key during gating; consume cooldown only after publication."""
    def __init__(self, cooldown_minutes=15):
        try:
            if not finite_number(cooldown_minutes) or cooldown_minutes <= 0:
                raise ValueError("Invalid cooldown type or value")
            cooldown_minutes = float(cooldown_minutes)
            seconds = cooldown_minutes * 60
            if not math.isfinite(seconds) or seconds <= 0:
                raise ValueError("Invalid derived cooldown")
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Alert cooldown must be finite and positive") from exc
        self.cooldown = seconds
        self._seen = {}
        self._pending = {}
        self._lock = threading.RLock()
        self._last_clock = None

    def _validate_tables(self):
        if not isinstance(self._seen, dict) or not isinstance(self._pending, dict):
            raise ValueError("Alert cooldown state tables are invalid")

    def _validated_clock(self):
        """Read under the lock; reject faults before changing reservation state."""
        self._validate_tables()
        if not finite_number(self.cooldown) or self.cooldown <= 0:
            raise ValueError("Alert cooldown must be finite real and positive")
        now = time.monotonic()
        if not finite_number(now) or now < 0:
            raise ValueError("Alert cooldown clock is invalid")
        previous = self._last_clock
        if previous is not None and (
                not finite_number(previous) or previous < 0 or now < previous):
            raise ValueError("Alert cooldown clock regressed or is invalid")
        return float(now)

    @staticmethod
    def _validate_seen(seen, now):
        if not finite_number(seen) or seen < 0 or seen > now:
            raise ValueError("Alert cooldown timestamp is invalid or in the future")

    @staticmethod
    def _key(pattern):
        try:
            timeframe, name, direction = pattern.timeframe, pattern.name, pattern.direction.value
        except AttributeError as exc:
            raise ValueError("Alert pattern metadata is invalid") from exc
        if (not isinstance(name, str) or not name.strip()
            or not isinstance(timeframe, str) or timeframe not in TIMEFRAME_SECONDS
            or not isinstance(direction, str) or direction not in {"BULLISH", "BEARISH", "NEUTRAL"}):
            raise ValueError("Alert pattern metadata is invalid")
        return f"{timeframe}|{name}|{direction}"

    @contextmanager
    def reserve(self, pattern):
        key = self._key(pattern)
        token = object()
        with self._lock:
            now = self._validated_clock()
            seen = self._seen.get(key)
            if key in self._seen:
                self._validate_seen(seen, now)
            blocked = key in self._pending or (key in self._seen and now-seen < self.cooldown)
            self._last_clock = now
            if not blocked:
                self._pending[key] = token
        if blocked:
            yield None
            return
        try:
            yield _AlertReservation(self, key, token)
        finally:
            with self._lock:
                if not isinstance(self._pending, dict):
                    raise ValueError("Alert reservation state table is invalid")
                if self._pending.get(key) is token:
                    del self._pending[key]

    def should_alert(self, pattern):
        """Backward-compatible one-step check/commit for simple callers."""
        with self.reserve(pattern) as slot:
            return slot.commit() if slot is not None else False

    def clear_old(self):
        with self._lock:
            now = self._validated_clock()
            # Validate the complete candidate snapshot before deleting anything.
            # A corrupt timestamp must not silently discard trusted history.
            for seen in self._seen.values():
                self._validate_seen(seen, now)
            retained = {key: seen for key, seen in self._seen.items() if now-seen < self.cooldown}
            self._last_clock = now
            self._seen = retained


# ── Sound alert ─────────────────────────────────────────────
def beep(buy: bool = True):
    """Windows: winsound. Others: terminal bell."""
    try:
        import winsound
        if buy:
            winsound.Beep(880, 300)   # high pitch = buy
            time.sleep(0.1)
            winsound.Beep(1100, 300)
        else:
            winsound.Beep(440, 400)   # low pitch = sell
            time.sleep(0.1)
            winsound.Beep(330, 400)
    except ImportError:
        print("\a", end="", flush=True)


# ── Desktop notification (Windows toast) ────────────────────
def desktop_notify(title: str, message: str):
    try:
        from win10toast import ToastNotifier
        t = ToastNotifier()
        t.show_toast(title, message, duration=8, threaded=True)
    except ImportError:
        return  # Optional dependency unavailable on this host.
    except Exception as exc:
        signal_logger.warning("Desktop alert failed: %s", exc)


# ── Console alert ────────────────────────────────────────────
RESET  = "\033[0m"
BOLD   = "\033[1m"
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
DIM    = "\033[2m"

def _color(p: Pattern) -> str:
    if p.direction == Direction.BULLISH:
        return GREEN
    elif p.direction == Direction.BEARISH:
        return RED
    return YELLOW

def console_alert(pattern: Pattern):
    c   = _color(pattern)
    sig = pattern.signal
    sep = "=" * 62

    print(f"\n{c}{BOLD}{sep}{RESET}")
    print(f"{c}{BOLD}  ● {sig}  |  {pattern.name}  [{pattern.timeframe}]{RESET}")
    print(f"{c}{sep}{RESET}")
    print(f"  Confidence  : {pattern.confidence:.0f}%")
    print(f"  Entry       : ${pattern.entry:,.2f}")
    print(f"  Stop Loss   : ${pattern.stop_loss:,.2f}")
    print(f"  Take Profit : ${pattern.take_profit:,.2f}")
    print(f"  R:R         : 1:{pattern.rr}")
    print(f"  Notes       : {pattern.notes}")
    print(f"{DIM}  Time        : {pattern.timestamp.strftime('%Y-%m-%d %H:%M:%S')}{RESET}")
    print(f"{c}{sep}{RESET}\n")


def log_signal(pattern: Pattern):
    signal_logger.info(
        f"{pattern.signal:<4} | {pattern.timeframe:<4} | "
        f"{pattern.name:<30} | "
        f"Conf:{pattern.confidence:.0f}% | "
        f"E:{pattern.entry:.2f} SL:{pattern.stop_loss:.2f} "
        f"TP:{pattern.take_profit:.2f} R:R 1:{pattern.rr} | "
        f"{pattern.notes}"
    )


# ── Master fire alert ────────────────────────────────────────
def fire_alert(pattern: Pattern,
               sound: bool = True,
               desktop: bool = True,
               webhook=None):
    console_alert(pattern)
    log_signal(pattern)
    if sound:
        try:
            beep(buy=pattern.direction == Direction.BULLISH)
        except Exception as exc:
            signal_logger.warning("Sound alert failed: %s", exc)
    if desktop:
        try:
            desktop_notify(
                title=f"BTCUSD {pattern.signal} — {pattern.name}",
                message=(f"[{pattern.timeframe}] Entry ${pattern.entry:,.2f} | "
                         f"SL ${pattern.stop_loss:,.2f} | TP ${pattern.take_profit:,.2f} | "
                         f"Conf {pattern.confidence:.0f}%")
            )
        except Exception as exc:
            signal_logger.warning("Desktop alert failed: %s", exc)
    if webhook is not None:
        try:
            # Round 92: enqueue, never block the scan loop on a slow
            # endpoint. Fall back to synchronous send for simple doubles.
            send_async = getattr(webhook, "send_async", None)
            if callable(send_async):
                send_async(pattern)
            else:
                webhook.send(pattern)
        except Exception as exc:
            signal_logger.warning("Webhook alert failed: %s", type(exc).__name__)
