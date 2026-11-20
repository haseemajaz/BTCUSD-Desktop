"""Opt-in DEMO execution. No live-account override or HTTP execution routes.

Every submission is journalled before send. An ambiguous broker result is never
retried. Stop disables new entries; it does not close positions or remove stops.
All native terminal operations share the scanner's MT5 connection lock.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_FLOOR
from pathlib import Path
import hashlib
import io
import json
import math
import re
import sqlite3
import threading
import time

from runtime_utils import finite_number, aware_utc
from patterns import Pattern, PatternType, Direction
from signal_lifecycle import qualify_live_pattern, TIMEFRAME_SECONDS
from live_safety import validate_live_quote
from risk_manager import RiskManager, RiskConfig
from news_gate import NewsGate

UTC = timezone.utc
MAGIC = 398800
MAX_CALENDAR_BYTES = 1024 * 1024

class Blocked(ValueError):
    """A safety gate blocked progress; inspect the journal for send status."""


def positive(value, label):
    if not finite_number(value) or value <= 0:
        raise Blocked(f'{label} must be a finite positive number')
    return float(value)


def exact_int(value, label):
    if type(value) is not int or value <= 0:
        raise Blocked(f'{label} must be a positive integer')
    return value


@dataclass(frozen=True)
class Limits:
    risk_pct: float
    lot_cap: float
    daily_loss_pct: float
    max_trades: int

    def __post_init__(self):
        for key, high in [('risk_pct', 2), ('lot_cap', 100), ('daily_loss_pct', 5)]:
            if positive(getattr(self, key), key) > high:
                raise Blocked(f'{key} exceeds hard limit {high}')
        exact_int(self.max_trades, 'Maximum trades')
        if self.max_trades > 10 or self.risk_pct > self.daily_loss_pct:
            raise Blocked('Maximum trades must be <=10; risk cannot exceed daily loss cap')


def account_key(account):
    exact_int(account.login, 'Account login')
    if not isinstance(account.server, str) or not account.server.strip():
        raise Blocked('Account server missing')
    if not isinstance(account.currency, str) or not account.currency.strip():
        raise Blocked('Account currency missing')
    return hashlib.sha256(f'{account.login}\0{account.server}\0{account.currency}'.encode()).hexdigest()


class Journal:
    """Local at-most-once intents, durable daily caps. Not a broker ledger.

    Unresolved INTENT/REVIEW entries block arming across restart. There is no
    automatic reset/reconciliation button. Broker review is required first.
    """
    def __init__(self, path):
        self.path = Path(path)
        # Process-local evidence cannot detect loss before this instance starts,
        # but prevents recreating a previously observed daily anchor.
        self._known_days = {}
        # Only process-local evidence; loss before startup cannot be inferred.
        self._known_usage = {}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db(create=True) as db:
            db.execute('CREATE TABLE IF NOT EXISTS days (account TEXT, day TEXT, equity REAL NOT NULL, loss_pct REAL NOT NULL, max_trades INTEGER NOT NULL, PRIMARY KEY(account,day))')
            db.execute('CREATE TABLE IF NOT EXISTS intents (account TEXT, event TEXT, day TEXT NOT NULL, risk REAL NOT NULL, status TEXT NOT NULL, request TEXT NOT NULL, response TEXT, created TEXT NOT NULL, PRIMARY KEY(account,event))')
            if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise Blocked('Execution journal integrity check failed')

    def db(self, *, create=False):
        # Only initialization may create the journal. All later connections
        # use SQLite mode=rw so disappearance cannot create an empty file.
        # This cannot detect replacement or loss across a fresh process.
        # Connections are explicit-close through a lightweight context manager.
        from contextlib import contextmanager
        @contextmanager
        def connect():
            target = self.path if create else self.path.resolve().as_uri() + "?mode=rw"
            db = sqlite3.connect(target, timeout=5, uri=not create)
            try:
                db.execute('PRAGMA synchronous=FULL')
                with db:
                    yield db
            finally:
                db.close()
        return connect()

    def assert_clear(self, key):
        with self.db() as db:
            if db.execute("SELECT 1 FROM intents WHERE account=? AND (status IS NULL OR status NOT IN ('DONE','NOT_SENT')) LIMIT 1", (key,)).fetchone():
                raise Blocked('Uncertain prior submission: review MT5 history and execution journal before further trading')

    @staticmethod
    def _daily(row):
        if (row is None or not all(finite_number(x) and x > 0 for x in row)
                or row[1] > 5 or type(row[2]) is not int or not 1 <= row[2] <= 10):
            raise Blocked('Invalid stored daily risk controls')
        return row

    def _usage_snapshot(self, db, key, day):
        """Reject loss or risk changes to reservations observed by this instance.

        At most ten same-day reservations are permitted by the hard trade cap.
        This checks record identity and risk, not broker fills or completeness
        before this process first observed the journal.
        """
        rows = db.execute('SELECT event,risk FROM intents WHERE account=? AND day=? LIMIT 11', (key, day)).fetchall()
        if len(rows) > 10:
            raise Blocked('Daily intent count exceeds the journal hard limit; retain journal and reconcile')
        current = {}
        for event, risk in rows:
            if (not isinstance(event, str) or not event.strip() or event in current
                    or not finite_number(risk) or risk <= 0):
                raise Blocked('Invalid daily intent identity or risk; retain journal and reconcile')
            current[event] = risk
        previous = self._known_usage.get((key, day), {})
        if any(event not in current or current[event] != risk for event, risk in previous.items()):
            raise Blocked('Previously observed daily reservation missing or changed; retain journal and reconcile')
        return current

    def day(self, key, day, equity, limits):
        positive(equity, 'Daily equity')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            saved = db.execute('SELECT equity,loss_pct,max_trades FROM days WHERE account=? AND day=?', (key, day)).fetchone()
            if saved is None:
                # Never replace an anchor already observed by this instance or
                # when surviving intents prove this account/day was used.
                prior = db.execute('SELECT 1 FROM intents WHERE account=? AND day=? LIMIT 1', (key, day)).fetchone()
                if (key, day) in self._known_days or prior:
                    raise Blocked('Daily risk anchor missing for a previously used account/day; retain journal and reconcile')
                db.execute('INSERT INTO days VALUES (?,?,?,?,?)', (key, day, equity, limits.daily_loss_pct, limits.max_trades))
                saved = (equity, limits.daily_loss_pct, limits.max_trades)
            base, cap, count = self._daily(saved)
            previous = self._known_days.get((key, day))
            if previous is not None and (base != previous[0] or cap > previous[1] or count > previous[2]):
                raise Blocked('Previously observed daily anchor changed or limits loosened; retain journal and reconcile')
            usage = self._usage_snapshot(db, key, day)
            # Tightening is durable too; later rearming/restart cannot restore
            # either of the larger first-arm limits.
            cap, count = min(cap, limits.daily_loss_pct), min(count, limits.max_trades)
            db.execute('UPDATE days SET loss_pct=?,max_trades=? WHERE account=? AND day=?', (cap, count, key, day))
            self._known_days[(key, day)] = (base, cap, count)
            self._known_usage[(key, day)] = usage
            return base, cap, count

    def seen(self, key, event):
        with self.db() as db:
            return db.execute('SELECT 1 FROM intents WHERE account=? AND event=?', (key, event)).fetchone() is not None

    def reserve(self, key, event, day, risk, request, equity, limits):
        positive(risk, 'Reserved risk')
        positive(equity, 'Reservation equity')
        if not isinstance(event, str) or not event.strip():
            raise Blocked('Reservation event identity must be non-empty text')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute("SELECT 1 FROM intents WHERE account=? AND (status IS NULL OR status NOT IN ('DONE','NOT_SENT')) LIMIT 1", (key,)).fetchone():
                raise Blocked('Unresolved intent appeared before reservation; broker review required')
            base, cap, max_trades = self._daily(db.execute('SELECT equity,loss_pct,max_trades FROM days WHERE account=? AND day=?', (key, day)).fetchone())
            usage = self._usage_snapshot(db, key, day)
            count, consumed, minimum = db.execute('SELECT COUNT(*),COALESCE(SUM(risk),0),MIN(risk) FROM intents WHERE account=? AND day=?', (key, day)).fetchone()
            if (type(count) is not int or count < 0 or not finite_number(consumed) or consumed < 0
                    or count and (not finite_number(minimum) or minimum <= 0)):
                raise Blocked('Invalid stored intent risk accounting')
            budget = base * min(cap, limits.daily_loss_pct) / 100
            # Account drawdown can come from manual/external trades as well as
            # this journal. Reserve against the worse of observed drawdown and
            # already-consumed stop risk, without double-counting our own loss.
            used = max(consumed, max(0., base - equity))
            if equity <= base - budget or count >= min(max_trades, limits.max_trades) or used + risk > budget + 1e-9:
                raise Blocked('Daily loss, reserved-risk or trade-count cap reached; rearming does not reset it')
            db.execute('INSERT INTO intents VALUES (?,?,?,?,?,?,?,?)', (key, event, day, risk, 'INTENT', json.dumps(request, allow_nan=False), None, datetime.now(UTC).isoformat()))
            usage[event] = risk
            self._known_usage[(key, day)] = usage

    def verify_reserved(self, key, event, day, risk, request, expected_day):
        """Check the intent and daily anchor from one point-in-time snapshot."""
        expected_request = json.dumps(request, allow_nan=False)
        with self.db() as db:
            db.execute('BEGIN')
            row = db.execute('SELECT day,risk,status,request FROM intents WHERE account=? AND event=?', (key,event)).fetchone()
            if row != (day, risk, 'INTENT', expected_request):
                raise Blocked('Reserved execution intent missing or changed; no submission')
            current = self._daily(db.execute('SELECT equity,loss_pct,max_trades FROM days WHERE account=? AND day=?', (key,day)).fetchone())
            if current != expected_day:
                raise Blocked('Daily risk anchor or limits changed after reservation; no submission')
            # A new same-day record after reserve can alter both count and
            # risk. Do not send against a different reservation set, even if
            # the addition appears harmless. This is a point-in-time check.
            expected_usage = self._known_usage.get((key, day))
            current_usage = self._usage_snapshot(db, key, day)
            if expected_usage is None or current_usage != expected_usage:
                raise Blocked('Daily reservation set changed after reservation; no submission')
            # An unresolved intent for this account on any day is a reason to
            # reconcile. Require this reservation to be the only one pending.
            pending = db.execute("SELECT event,day,status FROM intents WHERE account=? AND (status IS NULL OR status NOT IN ('DONE','NOT_SENT')) LIMIT 2", (key,)).fetchall()
            if pending != [(event, day, 'INTENT')]:
                raise Blocked('Other unresolved execution intent appeared; retain journal and reconcile')

    def finish(self, key, event, status, response):
        if status not in {'DONE', 'REVIEW', 'NOT_SENT'}:
            raise ValueError('Invalid execution outcome')
        with self.db() as db:
            changed = db.execute("UPDATE intents SET status=?,response=? WHERE account=? AND event=? AND status='INTENT'", (status, json.dumps(response, allow_nan=False), key, event)).rowcount
            if changed != 1:
                raise Blocked('Execution outcome did not transition exactly one pending intent')


class MT5Broker:
    """An additional lease, never an independent initialize/shutdown client."""
    def __init__(self, symbol):
        import mt5_feed
        self.api = mt5_feed.mt5
        self.lock = mt5_feed.MT5Feed._connection_lock
        self.feed = mt5_feed.MT5Feed(symbol)
        self.symbol = symbol
        try:
            if not self.feed.connect() or self.feed.symbol != symbol:
                raise Blocked('Exact selected BTCUSD contract unavailable')
            with self.lock:
                info = self.api.symbol_info(symbol)
                if (info is None or info.currency_base != 'BTC' or info.currency_profit != 'USD'):
                    raise Blocked('Only a broker-identified BTC/USD contract is supported')
        except Exception:
            self.feed.disconnect()
            raise

    def close(self):
        self.feed.disconnect()

    def tick(self):
        return self.feed.get_tick()

    def generation(self):
        return self.feed.snapshot_identity()[0]


class AutoTrader:
    def __init__(self, broker, source, journal, data_dir, *, clock=None):
        self.broker, self.source, self.journal = broker, source, journal
        self.data_dir = Path(data_dir)
        self.clock = clock or (lambda: datetime.now(UTC))
        self.lock = threading.RLock()
        self.armed = False
        self.reason = 'DISARMED: configure risk and lots from the Auto Trader menu'
        self.limits = None
        self.key = self.pin = self.armed_at = self.day_key = None
        self.risk = None
        self._calendar_digest = None
        self.last_ticket = None
        self.shutdown = threading.Event()
        self._session_cancel = threading.Event()
        self.thread = None

    def _account(self):
        api = self.broker.api
        account, terminal = api.account_info(), api.terminal_info()
        if account is None or terminal is None:
            raise Blocked('MT5 account or terminal unavailable')
        # Explicit equality, not truthiness; CONTEST and REAL always rejected.
        if type(account.trade_mode) is not int or account.trade_mode != api.ACCOUNT_TRADE_MODE_DEMO:
            raise Blocked('DEMO accounts only. Real and contest accounts are blocked in this build')
        if (account.trade_allowed is not True or account.trade_expert is not True
                or terminal.connected is not True or terminal.trade_allowed is not True
                or terminal.tradeapi_disabled is not False):
            raise Blocked('MT5/account algorithmic trading permission is disabled')
        positive(account.equity, 'Equity')
        if not finite_number(account.margin_free) or account.margin_free < 0:
            raise Blocked('Account free margin is unavailable, negative or non-finite')
        return account

    def preview(self):
        with self.lock, self.broker.lock:
            account = self._account()
            return dict(login=account.login, server=account.server, currency=account.currency,
                        equity=account.equity, symbol=self.broker.symbol, mode='DEMO',
                        news_calendar=str(self.data_dir / 'news_calendar.csv'))

    def arm(self, limits, *, confirmation, news_reviewed, cancel_event=None):
        if not isinstance(limits, Limits):
            raise Blocked('Validated limits required')
        permit = threading.Event() if cancel_event is None else cancel_event
        if not isinstance(permit, threading.Event):
            raise Blocked('Invalid session cancellation permit')
        with self.lock, self.broker.lock:
            self._session_cancel.set()  # revoke the previous session, if any
            self._session_cancel = permit
            self.armed = False
            self._calendar_digest = None
            self._check_session(arming=True)
            # Even a failed reconfiguration stops the previous session.
            self.armed = False
            self.reason = 'DISARMED: setup not completed'
            account = self._account()
            expected = dict(login=account.login, server=account.server, currency=account.currency, symbol=self.broker.symbol)
            if (not isinstance(confirmation, dict) or confirmation != expected
                    or type(confirmation.get('login')) is not int or news_reviewed is not True):
                raise Blocked('Current demo account must match the reviewed setup; confirm calendar review')
            now = aware_utc(self.clock(), 'Arm timestamp')
            reviewed_calendar = self._news(now)
            self._check_session(arming=True)
            self._calendar_digest = reviewed_calendar._execution_digest
            snapshot = self.source.capture()
            if snapshot.get('symbol') != self.broker.symbol or not self.source.valid(snapshot):
                raise Blocked('Wait for a fresh completed scan of this exact BTCUSD contract')
            key = account_key(account)
            self.journal.assert_clear(key)
            day_key = now.date().isoformat()
            base, cap, count = self.journal.day(key, day_key, account.equity, limits)
            if account.equity <= base * (1 - min(cap, limits.daily_loss_pct)/100):
                raise Blocked('Persisted daily equity-loss cap reached')
            self.key, self.pin = key, (account.login, account.server, account.currency)
            effective = Limits(limits.risk_pct, limits.lot_cap, min(cap, limits.daily_loss_pct), min(count, limits.max_trades))
            self.armed_at, self.day_key, self.limits = now, day_key, effective
            self.risk = RiskManager(RiskConfig(risk_pct=limits.risk_pct,
                max_daily_loss_pct=min(cap, limits.daily_loss_pct)),
                state_path=self.data_dir / f'demo-risk-{key}.json')
            # Refuse a changed calendar even if it changed during setup.
            self._news(aware_utc(self.clock(), 'Final arm timestamp'))
            self.reason = 'ARMED (DEMO): waiting for a NEW eligible confirmation after arming'
            self._check_session(arming=True)
            self.armed = True
            return self.status()

    def _news(self, now):
        path = self.data_dir / 'news_calendar.csv'
        if not path.is_file():
            raise Blocked('News calendar missing or not a regular file; review/update application/engine/data/news_calendar.csv')
        try:
            # Parse and fingerprint the very same bounded byte snapshot.
            with path.open('rb') as handle:
                raw = handle.read(MAX_CALENDAR_BYTES + 1)
        except FileNotFoundError as exc:
            raise Blocked('News calendar missing; review/update application/engine/data/news_calendar.csv') from exc
        if len(raw) > MAX_CALENDAR_BYTES:
            raise Blocked('News calendar exceeds 1 MiB; stop and review the file')
        digest = hashlib.sha256(raw).digest()
        if self._calendar_digest is not None and digest != self._calendar_digest:
            raise Blocked('News calendar changed since setup; stop, review it and configure again')
        calendar = NewsGate.from_stream(io.StringIO(raw.decode('utf-8-sig'), newline=''))
        calendar._execution_digest = digest
        # A typo in a manual event must not silently turn HIGH into a
        # non-blocking impact. Validate every row, including unrelated
        # currencies, before using this calendar for demo authorization.
        for event in calendar.events:
            if not re.fullmatch(r'[A-Z]{3}', event.currency):
                raise Blocked('News calendar currency must be a three-letter ASCII code (for example USD or BTC)')
            if event.impact not in {'HIGH', 'MEDIUM', 'LOW'}:
                raise Blocked('News calendar impact must be HIGH, MEDIUM or LOW; review every row')
        decision = calendar.evaluate(now)
        if decision.blocked:
            raise Blocked(decision.reason)
        return calendar

    def status(self):
        with self.lock:
            return dict(armed=self.armed, mode='DEMO ONLY', reason=self.reason,
                        account=self.pin[0] if self.pin else None,
                        symbol=self.broker.symbol, last_ticket=self.last_ticket,
                        limits=vars(self.limits) if self.limits else None)

    def _check_session(self, *, arming=False):
        if self.shutdown.is_set() or self._session_cancel.is_set():
            raise Blocked('Session cancelled/stopped or trader permanently closed; configure a fresh session')
        if not arming and not self.armed:
            raise Blocked('Session is disarmed')

    def stop(self, reason='Stopped by user; existing broker positions are NOT closed'):
        # Revoke before waiting for an arm/preflight that holds the owner lock.
        # An already in-flight order_send can still complete before return.
        self._session_cancel.set()
        with self.lock:
            self.armed = False
            self.reason = reason
        return self.status()

    def stop_if_session(self, permit, reason='Setup cancelled; new entries disabled'):
        permit.set()
        with self.lock:
            if self._session_cancel is permit:
                self.armed = False
                self.reason = reason
        return self.status()

    def start_worker(self):
        with self.lock:
            if self.thread is not None or self.shutdown.is_set():
                raise RuntimeError('Execution worker already started or trader closed')
            def work():
                try:
                    while not self.shutdown.wait(1):
                        self.step()
                finally:
                    self.stop('Execution worker stopped; new entries disabled')
            self.thread = threading.Thread(target=work, name='demo-auto-trader', daemon=True)
            try:
                self.thread.start()
            except BaseException:
                self.shutdown.set()
                self._session_cancel.set()
                self.armed = False
                raise

    def close(self):
        self.shutdown.set()
        self.stop('Application closing: new entries disabled')
        if self.thread and self.thread.is_alive():
            self.thread.join(10)
            if self.thread.is_alive():
                raise RuntimeError('Execution worker did not stop; do not restart until MT5 is checked')
        self.broker.close()

    def _pattern(self, row, now):
        if not isinstance(row, dict) or not isinstance(row.get('event_id'), str) or not 1 <= len(row['event_id']) <= 400:
            raise Blocked('Signal identity missing')
        if row.get('grade') not in {'A', 'B'} or positive(row.get('confidence'), 'Confidence') < 72:
            raise Blocked('Signal grade/confidence not executable')
        stamp = aware_utc(datetime.fromisoformat(row['signal_time']), 'Signal time')
        expiry = aware_utc(datetime.fromisoformat(row['expires_utc']), 'Signal expiry')
        tf = row['timeframe']
        if tf not in TIMEFRAME_SECONDS or stamp + timedelta(seconds=TIMEFRAME_SECONDS[tf]) <= self.armed_at:
            raise Blocked('Pre-arm or unsupported confirmation is not a new trade')
        if now > expiry or row.get('lifecycle_status') != 'ACTIONABLE':
            raise Blocked('Signal is expired or not actionable')
        direction = Direction(row['direction'])
        if row.get('signal') != ('BUY' if direction == Direction.BULLISH else 'SELL'):
            raise Blocked('Signal side mismatch')
        pattern = Pattern(row['name'], PatternType(row['type']), direction, row['confidence'], tf,
                          stamp, row['setup_entry'], row['sl'], row['tp'],
                          notes=row.get('notes', ''), setup_atr=row.get('setup_atr'),
                          entry_mode=row.get('entry_mode', ''))
        pattern._grade = row['grade']
        return pattern

    def _request(self, row, account, now):
        api, symbol = self.broker.api, self.broker.symbol
        tick = self.broker.tick()
        gate = validate_live_quote(tick, as_of=now, max_age=5)
        if not gate['accepted']:
            raise Blocked(gate['reason'])
        pattern = self._pattern(row, now)
        pattern, lifecycle = qualify_live_pattern(pattern, bid=tick['bid'], ask=tick['ask'], as_of=now)
        if pattern is None:
            raise Blocked(lifecycle['reason'])
        pattern._grade = row['grade']
        info = api.symbol_info(symbol)
        if (info is None or info.currency_base != 'BTC' or info.currency_profit != 'USD'
                or info.trade_mode != api.SYMBOL_TRADE_MODE_FULL):
            raise Blocked('Contract is not an enabled broker-identified BTC/USD market')
        if type(info.filling_mode) is not int or not (info.filling_mode & api.SYMBOL_FILLING_FOK):
            raise Blocked('This build requires broker Fill-or-Kill support; no partial-fill fallback')
        point = positive(info.point, 'Broker point')
        tick_size = positive(info.trade_tick_size, 'Tick size')
        if type(info.digits) is not int or not 0 <= info.digits <= 10:
            raise Blocked('Invalid broker digits')
        quantum = Decimal(1).scaleb(-info.digits)
        if Decimal(str(point)) != quantum or Decimal(str(tick_size)) % quantum != 0:
            raise Blocked('Broker point/tick size is inconsistent with digits; refusing price rounding')
        for value in (pattern.entry, pattern.stop_loss, pattern.take_profit):
            price = Decimal(str(positive(value, 'Order price')))
            if price % Decimal(str(tick_size)) != 0 or price % quantum != 0:
                raise Blocked('Entry/SL/TP not exactly on broker tick/precision grid; refusing to move levels')
        distances = (info.trade_stops_level, info.trade_freeze_level)
        if any(not finite_number(v) or v < 0 for v in distances):
            raise Blocked('Invalid broker stop/freeze distance')
        stop_points = max(distances)
        ref = tick['bid'] if pattern.signal == 'BUY' else tick['ask']
        distance = min(ref-pattern.stop_loss, pattern.take_profit-ref) if pattern.signal == 'BUY' else min(pattern.stop_loss-ref, ref-pattern.take_profit)
        if distance <= stop_points * point:
            raise Blocked('SL/TP violates broker stop/freeze distance')
        spec = {k: getattr(info, k) for k in ('trade_tick_size', 'trade_tick_value', 'trade_tick_value_loss', 'volume_min', 'volume_max', 'volume_step', 'digits')}
        plan = self.risk.build_plan(pattern, symbol=symbol, equity=account.equity,
                                    spread=tick['ask']-tick['bid'], symbol_spec=spec)
        if not plan.approved:
            raise Blocked(plan.reason)
        order_type = api.ORDER_TYPE_BUY if pattern.signal == 'BUY' else api.ORDER_TYPE_SELL
        # Reserve 20 broker points of adverse movement in the risk budget.
        # Stops/gaps/commission can still make realised loss exceed this estimate.
        deviation = 20
        adverse = pattern.entry + deviation*point*(1 if pattern.signal == 'BUY' else -1)
        raw_loss = api.order_calc_profit(order_type, symbol, info.volume_min, adverse, pattern.stop_loss)
        if not finite_number(raw_loss) or raw_loss >= 0:
            raise Blocked('Broker loss calculation unavailable or non-loss at stop')
        unit_loss = -raw_loss / info.volume_min
        budget = account.equity * self.limits.risk_pct/100
        raw_lots = min(plan.lots, self.limits.lot_cap, info.volume_max, budget/unit_loss)
        steps = (Decimal(str(raw_lots))/Decimal(str(info.volume_step))).to_integral_value(rounding=ROUND_FLOOR)
        lots = float(steps * Decimal(str(info.volume_step)))
        if not info.volume_min <= lots <= info.volume_max or lots <= 0:
            raise Blocked('Risk/lot cap cannot afford broker minimum volume; never rounded up')
        loss = api.order_calc_profit(order_type, symbol, lots, adverse, pattern.stop_loss)
        if not finite_number(loss) or loss >= 0 or -loss > budget + 1e-8:
            raise Blocked('Final broker-calculated stop risk exceeds budget')
        margin = api.order_calc_margin(order_type, symbol, lots, adverse)
        if not finite_number(margin) or margin < 0 or not finite_number(account.margin_free) or margin > account.margin_free * .9:
            raise Blocked('Insufficient or unavailable margin (10% free-margin buffer required)')
        request = dict(action=api.TRADE_ACTION_DEAL, symbol=symbol, volume=lots, type=order_type,
                       price=pattern.entry, sl=pattern.stop_loss,
                       tp=pattern.take_profit, deviation=deviation, magic=MAGIC,
                       comment='BTCUSD demo auto', type_time=api.ORDER_TIME_GTC,
                       type_filling=api.ORDER_FILLING_FOK)
        return request, -loss, tick

    def step(self):
        with self.lock:
            if not self.armed:
                return False
            try:
                with self.broker.lock:
                    return self._step_locked()
            except Exception as exc:
                # Data/native/storage failures stop automation rather than
                # letting a background thread die while the UI says ARMED.
                self.stop(f'DISARMED: {type(exc).__name__}: {str(exc)[:250]}')
                return False

    def _step_locked(self):
        self._check_session()
        started = time.monotonic()
        now = aware_utc(self.clock(), 'Execution timestamp')
        if now < self.armed_at or now-self.armed_at > timedelta(hours=4) or now.date().isoformat() != self.day_key:
            raise Blocked('Session expired/UTC day changed. Review calendar and configure again')
        account = self._account()
        if (account.login, account.server, account.currency) != self.pin or account_key(account) != self.key:
            raise Blocked('MT5 account changed since confirmation')
        daily_state = self.journal.day(self.key, self.day_key, account.equity, self.limits)
        base, cap, _ = daily_state
        if account.equity <= base*(1-min(cap, self.limits.daily_loss_pct)/100):
            raise Blocked('Daily account-wide equity-loss stop reached')
        self.journal.assert_clear(self.key)
        api, symbol = self.broker.api, self.broker.symbol
        positions, orders = api.positions_get(symbol=symbol), api.orders_get(symbol=symbol)
        if positions is None or orders is None:
            raise Blocked('Unable to verify open positions/pending orders')
        if positions or orders:
            self.reason = 'ARMED (DEMO): waiting; this contract already has a position or pending order'
            return False
        self._news(now)
        snapshot = self.source.capture()
        if snapshot.get('symbol') != symbol or not self.source.valid(snapshot):
            self.reason = 'ARMED (DEMO): waiting for a fresh exact-contract analysis publication'
            return False
        published_account = snapshot.get('account', {})
        if (published_account.get('login'), published_account.get('server'), published_account.get('currency')) != self.pin:
            raise Blocked('Published analysis belongs to a different account')
        final_vote = snapshot.get('diag', {}).get('final_vote', {})
        if (final_vote.get('side') not in ('BUY', 'SELL') or final_vote.get('conflict') is not False
                or type(final_vote.get('agreeing_groups')) is not int or final_vote['agreeing_groups'] < 2):
            self.reason = 'ARMED (DEMO): waiting for two independent agreeing evidence groups'
            return False
        for row in snapshot.get('signals', []):
            if row.get('signal') != final_vote['side'] or self.journal.seen(self.key, row.get('event_id')):
                continue
            try:
                request, risk, tick = self._request(row, account, now)
            except (Blocked, KeyError, TypeError, ValueError) as exc:
                self.reason = 'ARMED (DEMO): signal skipped: ' + str(exc)[:180]
                continue
            equity_at_preflight, margin_at_preflight = account.equity, account.margin_free
            checked = api.order_check(request)
            if checked is None or type(checked.retcode) is not int or checked.retcode != 0:
                raise Blocked('MT5 preflight rejected/unavailable; no submission was made')
            # Lock publication state through intent+send, not just a stale
            # snapshot comparison. Scanner invalidation waits for this boundary.
            with self.source.guard(snapshot) as publication_still_ready:
                final_now = aware_utc(self.clock(), 'Final execution timestamp')
                if (final_now-now).total_seconds() > 2 or final_now < now:
                    raise Blocked('Preflight took too long; reconfigure rather than send stale prices')
                self._news(final_now)
                final_account = self._account()
                if (final_account.login, final_account.server, final_account.currency) != self.pin:
                    raise Blocked('Account changed during preflight')
                if final_account.equity < equity_at_preflight or final_account.margin_free < margin_at_preflight:
                    raise Blocked('Equity/free margin deteriorated during preflight')
                latest = self.broker.tick()
                if not validate_live_quote(latest, as_of=final_now, max_age=5)['accepted'] or any(latest[k] != tick[k] for k in ('bid', 'ask')):
                    raise Blocked('Quote changed during preflight; no stale-price submission')
                # Re-run lifecycle expiry and arming eligibility at the boundary.
                final_pattern = self._pattern(row, final_now)
                if qualify_live_pattern(final_pattern, bid=latest['bid'], ask=latest['ask'], as_of=final_now)[0] is None:
                    raise Blocked('Confirmation entry window expired during preflight')
                if api.positions_get(symbol=symbol) != () or api.orders_get(symbol=symbol) != ():
                    raise Blocked('Position/order state changed or became unavailable before submission')
                event = row['event_id']
                self.journal.reserve(self.key, event, self.day_key, risk, request, final_account.equity, self.limits)
                try:
                    # Reservation/storage/native reads can block. Authorization
                    # must be checked AFTER they finish, not at an earlier time.
                    self._check_session()
                    send_account = self._account()
                    send_tick = self.broker.tick()
                    if api.positions_get(symbol=symbol) != () or api.orders_get(symbol=symbol) != ():
                        raise Blocked('Position/order state changed after reservation')
                    send_now = aware_utc(self.clock(), 'Send-boundary timestamp')
                    self._check_session()
                    send_calendar = self._news(send_now)
                    if (send_now < now or (send_now-now).total_seconds() > 2
                            or send_now.date().isoformat() != self.day_key
                            or send_now-self.armed_at > timedelta(hours=4)):
                        raise Blocked('Preflight/reservation expired before broker submission')
                    if (send_account.login, send_account.server, send_account.currency) != self.pin:
                        raise Blocked('Account changed after intent reservation')
                    if send_account.equity < equity_at_preflight or send_account.margin_free < margin_at_preflight:
                        raise Blocked('Account equity/margin deteriorated after reservation')
                    if (not validate_live_quote(send_tick, as_of=send_now, max_age=5)['accepted']
                            or any(send_tick[k] != tick[k] for k in ('bid','ask'))):
                        raise Blocked('Quote unavailable or changed after reservation')
                    send_pattern = self._pattern(row, send_now)
                    if qualify_live_pattern(send_pattern, bid=send_tick['bid'], ask=send_tick['ask'], as_of=send_now)[0] is None:
                        raise Blocked('Confirmation expired after reservation')
                    if not callable(publication_still_ready) or not publication_still_ready():
                        raise Blocked('Publication no longer authorizes the send boundary')
                    generation = snapshot.get('feed_generation')
                    if type(generation) is not int or generation != self.broker.generation():
                        raise Blocked('Broker connection generation differs from published analysis')
                    # Recalculate against CURRENT broker economics/specification, not
                    # just unchanged prices. Never send a changed order or reserve
                    # less than its newly calculated risk.
                    verified, current_risk, verified_tick = self._request(row, send_account, send_now)
                    if verified != request or current_risk > risk + 1e-9:
                        raise Blocked('Broker sizing/risk changed after reservation; configure again')
                    if any(verified_tick[k] != tick[k] for k in ('bid', 'ask')):
                        raise Blocked('Quote changed during final broker risk calculation')
                    boundary_account = self._account()
                    if (boundary_account.login, boundary_account.server, boundary_account.currency) != self.pin:
                        raise Blocked('Account changed during final risk calculation')
                    if boundary_account.equity < equity_at_preflight or boundary_account.margin_free < margin_at_preflight:
                        raise Blocked('Account equity/margin deteriorated during final risk calculation')
                    boundary_tick = self.broker.tick()
                    if any(boundary_tick[k] != tick[k] for k in ('bid', 'ask')):
                        raise Blocked('Quote changed after final risk calculation')
                    if api.positions_get(symbol=symbol) != () or api.orders_get(symbol=symbol) != ():
                        raise Blocked('Position/order state changed during final risk calculation')
                    if not publication_still_ready() or generation != self.broker.generation():
                        raise Blocked('Publication/connection changed during final risk calculation')
                    # Re-read the durable reservation after final checks. SQLite
                    # mode=rw does not recreate a disappeared journal. This is
                    # a point-in-time check, not a filesystem lock against removal.
                    self.journal.verify_reserved(self.key, event, self.day_key, risk, request, daily_state)
                    # Re-read after the journal/native work, then evaluate this
                    # exact snapshot again against the fresh final wall clock.
                    send_calendar = self._news(send_now)
                    # All potentially blocking disk/native/publication work is above
                    # this point. Use a fresh wall clock AND monotonic duration;
                    # rollback of the system clock cannot extend this lease.
                    boundary_now = aware_utc(self.clock(), 'Last send-boundary timestamp')
                    elapsed = time.monotonic() - started
                    if (elapsed < 0 or elapsed > 2 or boundary_now < send_now
                            or (boundary_now-now).total_seconds() > 2
                            or boundary_now.date().isoformat() != self.day_key
                            or boundary_now-self.armed_at > timedelta(hours=4)):
                        raise Blocked('Final checks exceeded execution lease; no stale submission')
                    if send_calendar.evaluate(boundary_now).blocked:
                        raise Blocked('News window entered during final checks')
                    if not validate_live_quote(boundary_tick, as_of=boundary_now, max_age=5)['accepted']:
                        raise Blocked('Quote expired during final checks')
                    boundary_pattern = self._pattern(row, boundary_now)
                    if qualify_live_pattern(boundary_pattern, bid=boundary_tick['bid'], ask=boundary_tick['ask'], as_of=boundary_now)[0] is None:
                        raise Blocked('Confirmation expired during final checks')
                    self._check_session()
                except Exception as exc:
                    # Proven no order_send call occurred. Keep the event and
                    # reserved budget for conservative dedup/daily accounting.
                    self.journal.finish(self.key, event, 'NOT_SENT', {'reason':str(exc)[:250]})
                    raise
                self.reason = 'DEMO submission in flight; stop waits for this call to finish'
                # From this point exceptions leave an unresolved durable intent.
                result = api.order_send(request)
                complete = (result is not None and type(result.retcode) is int
                            and result.retcode == api.TRADE_RETCODE_DONE
                            and type(result.order) is int and result.order > 0
                            and type(result.deal) is int and result.deal > 0
                            and finite_number(result.volume)
                            and math.isclose(result.volume, request['volume'], rel_tol=0, abs_tol=1e-9))
                protected = False
                verification_error = None
                if complete:
                    try:
                        def same_execution_context():
                            observed = self._account()
                            return ((observed.login, observed.server, observed.currency) == self.pin
                                and account_key(observed) == self.key
                                and generation == self.broker.generation())
                        # A matching-looking position on a different account or
                        # connection is not evidence about this durable intent.
                        if not same_execution_context():
                            raise Blocked('Account/connection changed during submission')
                        current = api.positions_get(symbol=symbol)
                        protected = (current is not None and len(current) == 1 and current[0].magic == MAGIC
                            and current[0].type == request['type']
                            and math.isclose(current[0].volume, request['volume'], rel_tol=0, abs_tol=1e-9)
                            and math.isclose(current[0].sl, request['sl'], rel_tol=0, abs_tol=1e-8)
                            and math.isclose(current[0].tp, request['tp'], rel_tol=0, abs_tol=1e-8))
                        if not same_execution_context():
                            raise Blocked('Account/connection changed while observing protection')
                    except Exception as exc:
                        protected = False
                        verification_error = f'{type(exc).__name__}: {str(exc)[:200]}'
                response = dict(retcode=getattr(result, 'retcode', None), order=getattr(result, 'order', None),
                                deal=getattr(result, 'deal', None), protected=protected)
                if verification_error is not None:
                    response['verification_error'] = verification_error
                self.journal.finish(self.key, event, 'DONE' if complete and protected else 'REVIEW', response)
                if not complete or not protected:
                    raise Blocked('Submission rejected/uncertain or protection unverified. Check MT5; NO automatic retry')
                self.last_ticket = result.order
                self.reason = f'ARMED (DEMO): ticket {result.order}; SL/TP observed. Waiting while position is open'
                return True
        return False
