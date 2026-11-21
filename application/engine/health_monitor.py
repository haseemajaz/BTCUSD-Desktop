"""In-process feed/candle/error health with completed-cycle monotonic freshness."""
from datetime import datetime, timezone
import time
from runtime_utils import aware_utc, finite_number
from signal_lifecycle import TIMEFRAME_SECONDS


# Round 77: one source for the quote-expiry threshold — the standalone
# scanner's HealthMonitor and the server loop's decision re-check both
# use it (the server previously hardcoded its own 30).
DEFAULT_MAX_TICK_AGE_SECONDS = 30


class HealthMonitor:
    def __init__(self, max_tick_age_seconds=DEFAULT_MAX_TICK_AGE_SECONDS, max_cycle_seconds=30):
        if not all(finite_number(x) and x > 0 for x in (max_tick_age_seconds,max_cycle_seconds)):
            raise ValueError("Health thresholds must be finite real positive numbers")
        self.max_tick_age = float(max_tick_age_seconds)
        self.max_cycle = float(max_cycle_seconds)
        self.last_tick_utc = None
        self.last_cycle_seconds = None
        self.last_cycle_monotonic = None
        self.last_candles = {}
        self.consecutive_errors = 0
        self.data_issue = None

    def tick(self, observed_at=None):
        self.last_tick_utc = aware_utc(datetime.now(timezone.utc) if observed_at is None else observed_at,
                                      "Broker tick timestamp")

    def candle(self, timeframe, open_time):
        if not isinstance(timeframe,str) or timeframe not in TIMEFRAME_SECONDS:
            raise ValueError("Candle health metadata timeframe is invalid")
        observed = aware_utc(open_time,"Candle health timestamp")
        self.last_candles[timeframe] = observed.isoformat()

    def cycle(self, seconds):
        if not finite_number(seconds) or seconds < 0:
            raise ValueError("Scanner cycle duration must be finite real and non-negative")
        observed = time.monotonic()
        if not finite_number(observed) or observed < 0:
            raise ValueError("Scanner cycle clock is invalid")
        if (not isinstance(self.consecutive_errors, int) or isinstance(self.consecutive_errors, bool)
                or not 0 <= self.consecutive_errors <= 1_000_000):
            raise ValueError("Health error counter is invalid")
        previous = self.last_cycle_monotonic
        if previous is not None and (
                not finite_number(previous) or previous < 0 or observed < previous):
            raise ValueError("Scanner cycle clock regressed or previous heartbeat is invalid")
        self.last_cycle_seconds = float(seconds)
        self.last_cycle_monotonic = observed
        self.consecutive_errors = 0

    def error(self):
        if not isinstance(self.consecutive_errors,int) or isinstance(self.consecutive_errors,bool) or not 0<=self.consecutive_errors<=1_000_000:
            raise ValueError("Health error counter is invalid")
        self.consecutive_errors = min(self.consecutive_errors+1,1_000_000)

    def snapshot(self):
        issues = []
        if self.data_issue is not None:
            if not isinstance(self.data_issue, str) or not self.data_issue.strip():
                issues.append("health fault metadata invalid")
            else:
                issues.append(self.data_issue)
        try:
            now = aware_utc(datetime.now(timezone.utc), "Health wall time")
        except ValueError:
            now = None
            issues.append("health wall clock invalid")
        controls_valid = all(finite_number(x) and x>0 for x in (self.max_tick_age,self.max_cycle))
        if not controls_valid:
            issues.append("health thresholds invalid")
        tick_age = None
        if self.last_tick_utc is not None:
            try:
                tick = aware_utc(self.last_tick_utc,"Health tick time")
                tick_age = (now-tick).total_seconds() if now is not None else None
            except (TypeError,ValueError):
                issues.append("tick timestamp invalid")
        if tick_age is None or (controls_valid and tick_age > self.max_tick_age):
            issues.append("tick feed stale")
        elif tick_age < -2:
            issues.append("tick timestamp in future")
        duration = self.last_cycle_seconds
        duration_valid = finite_number(duration) and duration>=0
        clock = time.monotonic()
        heartbeat = self.last_cycle_monotonic
        cycle_age = clock-heartbeat if finite_number(clock) and clock>=0 and finite_number(heartbeat) and heartbeat>=0 else None
        if not duration_valid or cycle_age is None:
            issues.append("scanner cycle unavailable or invalid")
        elif cycle_age < 0 or (controls_valid and cycle_age>self.max_cycle):
            issues.append("scanner cycle stalled or clock invalid")
        if duration_valid and controls_valid and duration>self.max_cycle:
            issues.append("scanner cycle slow")
        errors = self.consecutive_errors
        errors_valid = isinstance(errors,int) and not isinstance(errors,bool) and 0<=errors<=1_000_000
        if not errors_valid:
            issues.append("scanner error counter invalid")
        elif errors>=3:
            issues.append("repeated scanner errors")
        candles = {}
        if not isinstance(self.last_candles,dict):
            issues.append("candle health metadata invalid")
        else:
            for timeframe, timestamp in self.last_candles.copy().items():
                try:
                    if timeframe not in TIMEFRAME_SECONDS:
                        raise ValueError("unknown timeframe")
                    observed = aware_utc(datetime.fromisoformat(timestamp), "Candle health time")
                    candles[timeframe] = observed.isoformat()
                    if now is not None and (now-observed).total_seconds() < -2:
                        issues.append("candle timestamp in future")
                except (TypeError,ValueError):
                    issues.append("candle health metadata invalid")
        return {"healthy":not issues,"issues":issues,"tick_age_seconds":tick_age,
                "last_cycle_seconds":float(duration) if duration_valid else None,
                "cycle_age_seconds":cycle_age if finite_number(cycle_age) else None,
                "consecutive_errors":errors if errors_valid else None,"last_candles":candles}
