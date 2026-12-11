"""
scanner.py — BTCUSD Pattern Scanner  (v4.0 — Accuracy Upgrade)
================================================================
Changes from v3.x:
  • SignalFilter integrated — HTF bias gate, confidence recal,
    dynamic SL/TP, session filter, dedup
  • HTF data (H1 + H4) fetched every cycle for gate checks
  • Signal report shows Grade (A/B/C) not raw %
  • Only A/B grade signals trigger alerts
  • Console output shows MTF confluence bias
"""

import time
import signal
import sys
import argparse
from datetime import datetime, timezone, timedelta

from mt5_feed import MT5Feed
from patterns import scan_all, build_market_context
from alerts import AlertDeduplicator, fire_alert
from webhook_alerts import WebhookAlerter
from gui_dashboard import GUIDashboard
from signal_filter import SignalFilter, compute_mtf_confluence, format_signal_report
from risk_manager import RiskConfig, RiskManager, format_trade_plan
from audit_log import AuditLogger
from regime_router import RegimeRouter
from news_gate import NewsGate
from trade_ledger import TradeLedger
from trade_checker import TradeChecker
from candle_logic import evaluate_candle_logics
from data_manager import TIMEFRAME_MINUTES
from live_history import collect_live_histories, history_signal_gate, frame_fingerprint
from live_safety import validate_live_quote
from strategy_voter import vote
from drift_monitor import DriftMonitor
from health_monitor import HealthMonitor
from playbook_strategies import detect_playbooks
from portfolio_risk import PortfolioRiskConfig, PortfolioRiskGuard
from asian_studies import detect_asian_studies
from bitcoin_native import BitcoinContextFeed, detect_bitcoin_native
from public_data import PublicDataHub, merge_context
from market_intelligence import build_intelligence, save_intelligence
from options_context import OptionsContextFeed
from candle_matrix import (
    build_candle_matrix, filter_signal_map, save_candle_matrix,
)
from trade_radar import scan_trade_radar, save_radar
from fib_fvg_analysis import build_fib_fvg_analysis, save_fib_fvg
from analysis_export import build_export_snapshot, save_export_snapshot
from fib_fvg_tracker import update_zone_tracker
from fib_fvg_research import build_fib_fvg_research, save_fib_fvg_research
from smc_price_action import build_smc_price_action, save_smc_price_action
from ma_rsi_analysis import build_ma_rsi_analysis, save_ma_rsi
from runtime_utils import resolve_project_path, finite_number
from signal_lifecycle import partition_entry_candidates, partition_live_signals, qualify_live_pattern

DEFAULT_CONFIG = {
    "symbol":           "BTCUSD",
    "timeframes":       ["M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1"],
    "htf_timeframes":   ["H1", "H4", "D1", "W1"],
    "bars":             500,
    "scan_interval":    10,
    "min_confidence":   72.0,
    "min_grade":        "B",
    "alert_sound":      True,
    "alert_desktop":    True,
    "alert_cooldown":   15,
    "alert_webhook_url": "",  # Round 91: opt-in webhook channel, off by default
    "risk_pct":         0.50,
    "max_daily_loss_pct": 2.0,
    "max_spread":       100.0,
    "max_spread_bps":   15.0,
    "news_calendar":    "data/news_calendar.csv",
    "news_minutes_before": 30,
    "news_minutes_after": 30,
    "ledger_path":       "data/super_agent.db",
    "paper_trade_expiry_hours": 24,
    "min_vote_groups":   2,
    "drift_min_trades":  20,
    "max_open_risk_pct": 1.0,
    "max_weekly_loss_pct": 4.0,
    "max_consecutive_losses": 3,
    "loss_cooldown_hours": 2.0,
    "max_trades_per_session": 2,
    "max_open_trades": 2,
    "enable_asian_studies": False,
    "crypto_context": "data/crypto_context.csv",
    "crypto_context_max_age_hours": 6.0,
    "options_context": "data/options_context.csv",
    "options_context_max_age_hours": 36.0,
    "public_data_enabled": True,
    "public_data_timeout": 4.0,
    "public_data_status_every": 6,
    "intelligence_status_every": 6,
    "dashboard":          True,
    "alert_types": {
        "CHART": True, "CANDLE": True, "SR": True,
        "INDICATOR": True, "VOLUME": True,
    }
}


class BTCUSDScanner:
    def __init__(self, config=None):
        try:
            self._initialize(config)
        except BaseException as primary:
            self._rollback_initialization(primary)
            raise

    def _rollback_initialization(self, primary):
        """Release acquired resources if construction cannot transfer ownership."""
        if getattr(self, "_initialization_cleanup_started", False):
            return
        self._initialization_cleanup_started = True
        self._shutdown_requested = True
        self._running = False

        def note(label, cleanup):
            try:
                primary.add_note(label + ": " + type(cleanup).__name__)
            except BaseException:
                pass  # Cleanup diagnostics cannot mask the construction error.

        for signum, previous in reversed(getattr(self, "_registered_signals", ())):
            try:
                signal.signal(signum, previous)
            except BaseException as cleanup:
                note("Scanner signal rollback failed", cleanup)
        for component, method in (("webhook", "close"), ("public_data", "stop"), ("feed", "disconnect"), ("ledger", "close")):
            try:
                resource = getattr(self, component, None)
                if resource is not None:
                    getattr(resource, method)()
            except BaseException as cleanup:
                note("Scanner initialization cleanup failed for " + component, cleanup)

    def _initialize(self, config=None):
        self.cfg   = {**DEFAULT_CONFIG, **(config or {})}
        for key in ("news_calendar", "ledger_path", "crypto_context", "options_context"):
            self.cfg[key] = str(resolve_project_path(self.cfg[key]))
        self.feed  = MT5Feed(symbol=self.cfg["symbol"])
        self.dedup = AlertDeduplicator(cooldown_minutes=self.cfg["alert_cooldown"])
        # Validated at load; an invalid configured URL fails loudly
        # here rather than silently never delivering.
        self.webhook = WebhookAlerter(
            self.cfg.get("alert_webhook_url", ""),
            cooldown_minutes=self.cfg["alert_cooldown"],
            # Round 93: persisted (bounded, URL-free) so the server's
            # /api/webhook/status can show deliveries after this
            # scanner process exits.
            delivery_log_path=resolve_project_path(
                "data/webhook_deliveries.jsonl"))
        self.dash  = GUIDashboard() if self.cfg["dashboard"] else None
        self.sf    = SignalFilter(
            min_confidence=self.cfg["min_confidence"],
            min_grade=self.cfg["min_grade"],
            max_per_tf_per_side=2,
            dedup_window_min=15,
        )
        self.risk = RiskManager(RiskConfig(
            risk_pct=self.cfg["risk_pct"],
            max_daily_loss_pct=self.cfg["max_daily_loss_pct"],
            max_spread_price=self.cfg["max_spread"],
            max_spread_bps=self.cfg["max_spread_bps"],
        ))
        self.audit = AuditLogger()
        self.router = RegimeRouter()
        self.news = NewsGate.from_csv(
            self.cfg["news_calendar"],
            minutes_before=self.cfg["news_minutes_before"],
            minutes_after=self.cfg["news_minutes_after"],
        )
        self.ledger = TradeLedger(self.cfg["ledger_path"])
        self.checker = TradeChecker(
            self.ledger, self.cfg["paper_trade_expiry_hours"]
        )
        self.drift = DriftMonitor(
            self.ledger, min_trades=self.cfg["drift_min_trades"]
        )
        self.portfolio_risk = PortfolioRiskGuard(
            self.ledger,
            PortfolioRiskConfig(
                max_open_risk_pct=self.cfg["max_open_risk_pct"],
                max_weekly_loss_pct=self.cfg["max_weekly_loss_pct"],
                max_consecutive_losses=self.cfg["max_consecutive_losses"],
                loss_cooldown_hours=self.cfg["loss_cooldown_hours"],
                max_trades_per_session=self.cfg["max_trades_per_session"],
                max_open_trades=self.cfg["max_open_trades"],
            ),
        )
        self.crypto_context = BitcoinContextFeed(
            self.cfg["crypto_context"], self.cfg["crypto_context_max_age_hours"]
        )
        self.options_context = OptionsContextFeed(
            self.cfg["options_context"], self.cfg["options_context_max_age_hours"]
        )
        self.public_data = PublicDataHub(
            enabled=self.cfg["public_data_enabled"],
            timeout=self.cfg["public_data_timeout"],
        )
        self._public_status_counter = 0
        self._intelligence_status_counter = 0
        self._fib_research_counter = 60
        self._fib_research_report = {}
        self.health = HealthMonitor(
            max_cycle_seconds=max(30, self.cfg["scan_interval"] * 2)
        )
        self._health_counter = 0
        self._running     = False
        self._shutdown_requested = False
        self._scan_errors = 0
        self._account     = {}
        self._account_identity = None
        self._history_quality = {}
        self._history_gate = {"blocked":True,"reason":"History not evaluated"}
        self._history_signature = None
        self._registered_signals = []
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous = signal.signal(signum, self._shutdown)
            self._registered_signals.append((signum, previous))

    def _shutdown(self, *args):
        """Signal callback: request stop, never close an interrupted transaction."""
        self._shutdown_requested = True
        self._running = False

    def _cleanup(self):
        """Owner-side best effort after startup/loop frames have unwound."""
        if getattr(self, "_cleanup_started", False):
            return self._cleanup_status
        self._cleanup_started = True
        self._cleanup_status = 1  # Reentrant callers cannot claim completion.
        self._shutdown()
        errors = []
        try:
            print("\n[Scanner] Shutting down...")
        except Exception as exc:
            errors.append({"component": "console", "error": type(exc).__name__})
        for component, method in (("webhook", "close"), ("public_data", "stop"), ("feed", "disconnect"), ("ledger", "close")):
            try:
                resource = getattr(self, component, None)
                if resource is not None:
                    getattr(resource, method)()
            except Exception as exc:
                try:
                    message = str(exc)[:240]
                except Exception:
                    message = "<unavailable error message>"
                errors.append({"component": component,
                               "error": f"{type(exc).__name__}: {message}"})
        self._shutdown_errors = errors
        self._cleanup_status = 1 if errors else 0
        for error in errors:
            try:
                print(f"[Shutdown] {error['component']}: {error['error']}", file=sys.stderr)
            except Exception:
                pass  # Diagnostic output failure cannot bypass resource cleanup.
        return self._cleanup_status

    def start(self):
        self._running = not getattr(self, "_shutdown_requested", False)
        try:
            self._start_runtime()
        finally:
            # Leave in-flight transaction contexts before closing their ledger.
            # Original startup/loop exceptions propagate after cleanup.
            cleanup_status = self._cleanup()
        if cleanup_status:
            raise SystemExit(cleanup_status)

    def _start_runtime(self):
        if not self._running:
            return
        print("=" * 60)
        # Local import: scanner-class AST tests exec BTCUSDScanner without
        # module globals, so the version is resolved here, at call time.
        from _version import __version__ as _scanner_version  # single source: _version.py
        print(f"  BTCUSD Super Agent  —  Research v{_scanner_version}")
        print(f"  Symbol    : {self.cfg['symbol']}")
        print(f"  Timeframes: {', '.join(self.cfg['timeframes'])}")
        print(f"  HTF Gate  : {', '.join(self.cfg['htf_timeframes'])} (bias filter active)")
        print(f"  Min Conf  : {self.cfg['min_confidence']}%  Min Grade: {self.cfg['min_grade']}")
        print(f"  Interval  : {self.cfg['scan_interval']}s")
        print("=" * 60)
        if not self._running:
            return
        self.public_data.start()
        if not self._running:
            return
        connected = self._connect_with_retry()
        if not self._running:
            return
        if not connected:
            print("[MT5] Initial connection unavailable; scanner will keep retrying.")
            print("[MT5] Optional public feeds continue in the background and cannot stop the scanner.")
        else:
            self._refresh_account()
        if not self._running:
            return
        if self.dash:
            self.dash.start()
            print("[Scanner] GUI window launched. Scanning...")
        else:
            print("[Scanner] Minimal console mode. Scanning...")
        if self._running:
            self._loop()

    def _connect_with_retry(self):
        """Retry only the known-transient connect() failure (Round 76).

        The audited asymmetry: the server retries startup failures, while
        the scanner exited the process when connect() raised — despite its
        own "will keep retrying" message. But the scanner's startup-error
        contract is load-bearing too (v3_9_35: a connect error must
        propagate unchanged so cleanup runs and the failure is visible).
        Reconciliation: the one genuinely transient raise — MT5
        initialized but terminal metadata not yet available — is retried
        a few times with short backoff; every other exception propagates
        immediately, unchanged. A False return stays non-fatal: the scan
        loop keeps retrying on later cycles.
        """
        delays = (2, 4, 8)
        attempt = 0
        while True:
            try:
                return self.feed.connect()
            except RuntimeError as exc:
                if "terminal metadata is unavailable" not in str(exc) \
                        or attempt >= len(delays) or not self._running:
                    raise
                delay = delays[attempt]
                attempt += 1
                print(f"[MT5] Terminal metadata pending; retrying in {delay}s.")
                waited = 0.0
                while self._running and waited < delay:
                    time.sleep(0.25)
                    waited += 0.25
                if not self._running:
                    return False

    def _refresh_account(self):
        """A missing snapshot is unavailable, never permission to use old equity."""
        def identity(account):
            if not isinstance(account, dict) or not finite_number(account.get("equity")):
                return None
            login, server, currency = account.get("login"), account.get("server"), account.get("currency")
            if (not isinstance(login, int) or isinstance(login, bool) or login < 1
                or not isinstance(server, str) or not server.strip()
                or not isinstance(currency, str) or not currency.strip()):
                return None
            return server.strip(), login, currency.strip().upper()
        previous = getattr(self, "_account_identity", None) or identity(self._account)
        snapshot = self.feed.get_account()
        current = identity(snapshot)
        self._account = {}
        if current is None:
            return self._account
        if previous is not None and current != previous:
            raise ValueError("Broker account identity changed; review account-scoped risk/ledger state")
        self._account_identity = current
        self._account = dict(snapshot)
        return self._account

    def _build_current_plan(self, pattern, tick):
        from live_history import require_feed_identity
        if hasattr(self, "_cycle_feed_identity"):
            require_feed_identity(self.feed, self._cycle_feed_identity)
        account = self._refresh_account()
        symbol_spec = self.feed.get_symbol_spec()
        if hasattr(self, "_cycle_feed_identity"):
            require_feed_identity(self.feed, self._cycle_feed_identity)
        return self.risk.build_plan(pattern, symbol=self.feed.symbol,
            equity=float(account.get("equity", 0)), spread=float(tick["ask"])-float(tick["bid"]),
            symbol_spec=symbol_spec)

    def _final_entry_check(self, pattern, tick):
        from live_history import require_feed_identity
        if hasattr(self, "_cycle_feed_identity"):
            try:
                require_feed_identity(self.feed, self._cycle_feed_identity)
            except ValueError as exc:
                return {"accepted": False, "reason": str(exc)}
        if getattr(self, "_shutdown_requested", False):
            return {"accepted": False, "reason": "Scanner shutdown requested"}
        now = datetime.now(timezone.utc)
        quote_time = tick.get("time")
        if not isinstance(quote_time, datetime) or quote_time.tzinfo is None or quote_time.utcoffset() is None:
            return {"accepted": False, "reason": "Final quote timestamp is invalid"}
        age = (now-quote_time.astimezone(timezone.utc)).total_seconds()
        if age < -2 or age > self.health.max_tick_age:
            return {"accepted": False, "reason": "Final quote is stale or future-dated"}
        live, decision = qualify_live_pattern(pattern, bid=tick.get("bid"), ask=tick.get("ask"), as_of=now)
        return {**decision, "accepted": live is not None}

    def _handle_scan_failure(self, message):
        self.health.error()
        self._scan_errors += 1
        self._account = {}
        self.health.data_issue = f"Feed unavailable: {message}"
        try:
            save_export_snapshot({"ready":False,"generated_utc":datetime.now(timezone.utc).isoformat(),
                "symbol":getattr(self.feed,"symbol","BTCUSD"),"signals":[],"candles":{},
                "history_quality":getattr(self,"_history_quality",{}),
                "history_signal_gate":{"blocked":True,"reason":self.health.data_issue}})
        except (OSError,ValueError) as exc:
            print(f"[Publication] Failed to persist blocked export: {exc}")
            self.health.error()
        if getattr(self,"dash",None):
            try:
                self.dash.update({}, {}, {}, {}, {"ready":False,"bias":"UNAVAILABLE",
                    "confidence":0,"risk_state":"FEED_BLOCKED","recommended_posture":self.health.data_issue}, {}, {})
            except Exception as exc:
                print(f"[GUI] Failed to clear blocked view: {exc}")
        print(f"[Scanner] Error #{self._scan_errors}: {message}")
        if self._scan_errors >= 10:
            print("[Scanner] Reconnecting...")
            self.feed.disconnect()
            time.sleep(5)
            self.feed.connect()
            self._scan_errors = 0
            return True
        return False

    def _fetch_htf_data(self):
        frames, reports = collect_live_histories(self.feed, self.cfg["htf_timeframes"], bars=300)
        for tf, df in frames.items():
            self._record_latest_candle(tf, df)
        return {tf: frames.get(tf) for tf in self.cfg["htf_timeframes"]}

    def _refresh_live_history(self):
        from live_history import capture_feed_identity
        required = list(dict.fromkeys(self.cfg["timeframes"] + self.cfg["htf_timeframes"]))
        frames, reports = collect_live_histories(self.feed, required, bars=self.cfg["bars"])
        gate = history_signal_gate(reports)
        signature = (capture_feed_identity(self.feed),
                     tuple((tf, (reports[tf].get("gap_locations") or [{}])[-1].get("after"))
                           for tf in frames))
        fingerprints = {tf:(str(df.index[-1]),frame_fingerprint(df)) for tf,df in frames.items()}
        old_fingerprints = getattr(self,"_history_fingerprints",{})
        revised = any(tf in old_fingerprints and old_fingerprints[tf][0]==row[0]
                      and old_fingerprints[tf][1]!=row[1] for tf,row in fingerprints.items())
        self._history_fingerprints = fingerprints
        if signature != getattr(self, "_history_signature", None) or revised:
            self._fib_research_report = {}
            self._fib_research_counter = 60
            self._history_signature = signature
        previous = getattr(self, "_history_quality", {})
        notice = tuple((tf,row["status"],row.get("usable_rows")) for tf,row in reports.items())
        old_notice = tuple((tf,row["status"],row.get("usable_rows")) for tf,row in previous.items())
        self._history_quality, self._history_gate = reports, gate
        self.health.data_issue = gate["reason"] if gate["blocked"] else None
        if notice != old_notice:
            self.audit.write("live_history_quality", {"histories":reports,"signal_gate":gate})
        for tf in list(self.health.last_candles):
            if tf not in frames:
                del self.health.last_candles[tf]
        for tf, df in frames.items():
            self._record_latest_candle(tf, df)
        base = {tf:frames[tf] for tf in self.cfg["timeframes"] if tf in frames}
        higher = {tf:frames.get(tf) for tf in self.cfg["htf_timeframes"]}
        return base, higher

    def _qualify_publication(self, tick, filtered):
        from live_history import require_feed_identity
        if hasattr(self, "_cycle_feed_identity"):
            require_feed_identity(self.feed, self._cycle_feed_identity)
        now = datetime.now(timezone.utc)
        if not validate_live_quote(tick,as_of=now,max_age=self.health.max_tick_age)["accepted"]:
            return None
        fresh, blocks = partition_live_signals(filtered,bid=tick["bid"],ask=tick["ask"],as_of=now)
        final_vote = vote(fresh,min_groups=self.cfg["min_vote_groups"])
        return fresh, blocks, final_vote

    def _history_wait(self, tick, started):
        reason = self._history_gate["reason"]
        print(f"[History] {reason}")
        save_export_snapshot({"ready":False,"generated_utc":datetime.now(timezone.utc).isoformat(),
            "symbol":self.feed.symbol,"closed_candles_only":True,"signals":[],"candles":{},
            "history_quality":self._history_quality,"history_signal_gate":self._history_gate})
        if self.dash:
            self.dash.update(tick, {}, self._account, {},
                {"ready":False,"bias":"UNAVAILABLE","confidence":0,"risk_state":"DATA_BLOCKED",
                 "recommended_posture":reason}, {}, {})
        self.health.cycle(time.perf_counter()-started)
        self._scan_errors = 0
        time.sleep(max(.5,self.cfg["scan_interval"]))

    def _record_latest_candle(self, tf, df):
        """Persist every newly observed closed candle and every candle rule."""
        if tf not in TIMEFRAME_MINUTES or df is None or len(df) == 0:
            return
        open_time = df.index[-1]
        close_time = open_time + timedelta(
            minutes=TIMEFRAME_MINUTES[tf]
        )
        self.ledger.record_candle(
            self.feed.symbol,
            tf,
            open_time,
            close_time,
            df.iloc[-1],
            evaluate_candle_logics(df),
        )
        self.health.candle(tf, open_time)

    def _loop(self):
        from live_history import capture_feed_identity, require_feed_identity
        acc_refresh = 0
        htf_dfs = {}

        while self._running:
            try:
                t0   = time.perf_counter()
                tick = self.feed.get_tick()
                if not tick:
                    self._handle_scan_failure("Broker tick unavailable")
                    htf_dfs = {}
                    time.sleep(3)
                    continue
                quote = validate_live_quote(tick, max_age=self.health.max_tick_age)
                tick_time = tick.get("time")
                if not quote["accepted"]:
                    self._handle_scan_failure(quote["reason"])
                    htf_dfs = {}
                    time.sleep(3)
                    continue
                self._cycle_feed_identity = capture_feed_identity(self.feed)
                self.health.tick(tick_time)
                checker_events = self.checker.check_tick(tick)
                for trade_id, action in checker_events:
                    if action != "MONITOR":
                        print(f"[TradeChecker] Trade #{trade_id}: {action}")

                acc_refresh += 1
                if acc_refresh >= 10:
                    self._refresh_account()
                    acc_refresh   = 0

                df_map, htf_dfs = self._refresh_live_history()
                require_feed_identity(self.feed, self._cycle_feed_identity)
                if not df_map:
                    self._history_wait(tick, t0)
                    continue
                # Optional data is confirmation-only. Missing/stale providers never stop
                # MT5 scanning and never become mandatory for a signal.
                self.public_data.start()  # watchdog: no-op while the poller is healthy
                manual_context = self.crypto_context.latest(datetime.now(timezone.utc))
                options_context = self.options_context.latest(datetime.now(timezone.utc))
                public_context = self.public_data.bitcoin_context()
                btc_context = merge_context(manual_context, public_context)
                public_snapshot = self.public_data.snapshot(tick.get("bid"))
                self._public_status_counter += 1
                if self._public_status_counter >= self.cfg["public_data_status_every"]:
                    ref = public_snapshot.get("reference_price")
                    dev = public_snapshot.get("broker_deviation_bps")
                    print(
                        f"[PublicData] {public_snapshot['online']}/{public_snapshot['total']} online | "
                        f"reference={ref if ref is not None else 'n/a'} | "
                        f"broker deviation={dev if dev is not None else 'n/a'} bps | "
                        "OPTIONAL / NON-BLOCKING"
                    )
                    self._public_status_counter = 0

                # Scan — One Engine (Round 76): shared detector pass via
                # scan_cycle (local import: this class is exec'd in
                # isolation by test harnesses). The scanner's extra
                # detectors ride along as callables; min_bars and the
                # propagate-on-error policy match the previous inline loop.
                from scan_cycle import scan_timeframes
                extras = [lambda df, tf: detect_bitcoin_native(df, tf, btc_context)]
                if self.cfg["enable_asian_studies"]:
                    extras.append(detect_asian_studies)
                raw_results = scan_timeframes(
                    {tf: df_map.get(tf) for tf in self.cfg["timeframes"]},
                    detectors=(scan_all, detect_playbooks),
                    extra_detectors=tuple(extras), min_bars=50)
                ctx_map = {
                    tf: build_market_context(df_map[tf], tf)
                    for tf in self.cfg["timeframes"]
                    if df_map.get(tf) is not None and len(df_map[tf]) >= 50
                }

                # Separate context before ranking/top-N so static conditions
                # cannot crowd genuine confirmation events out of the filter.
                raw_results, setup_watchlist = partition_entry_candidates(
                    raw_results
                )

                # Filter
                # Do not consume the filter's dedup window before live-entry
                # qualification. Persistent context belongs on the watchlist,
                # not in the trade/alert stream.
                filtered, htf_bias, regime, kz_active, kz_name = \
                    self.sf.process(raw_results, htf_dfs, apply_dedup=False)
                filtered, route_reasons = self.router.filter_results(
                    filtered, regime
                )
                scan_time = datetime.now(timezone.utc)
                decision_tick_age = (scan_time - tick_time).total_seconds()
                if decision_tick_age > self.health.max_tick_age:
                    self._history_gate = {"blocked":True,"reason":"Quote expired during standalone analysis",
                                          "blocked_timeframes":[]}
                    self.health.data_issue = self._history_gate["reason"]
                    self._history_wait(tick,t0)
                    continue
                filtered, lifecycle_watchlist = partition_live_signals(
                    filtered,
                    bid=float(tick.get("bid") or tick.get("mid") or 0),
                    ask=float(tick.get("ask") or tick.get("mid") or 0),
                    as_of=scan_time,
                )
                for row in setup_watchlist + lifecycle_watchlist:
                    if row.get("status") not in {"WATCHLIST"}:
                        self.audit.write("entry_lifecycle_block", row)
                if self._history_gate["blocked"]:
                    filtered = {tf:[] for tf in filtered}
                intelligence = build_intelligence(
                    tick=tick, df_map=df_map, filtered=filtered,
                    public_snapshot=public_snapshot, btc_context=btc_context,
                    options_context=options_context,
                )
                save_intelligence(intelligence)
                all_candle_frames = {**htf_dfs, **df_map}
                candle_matrix = build_candle_matrix(
                    all_candle_frames, self.cfg["timeframes"]
                )
                save_candle_matrix(candle_matrix)
                filtered, candle_blocks = filter_signal_map(
                    candle_matrix, filtered
                )
                for row in candle_blocks:
                    self.audit.write("candle_matrix_block", {
                        **row, "matrix": candle_matrix.to_dict(),
                    })
                vote_result = vote(
                    filtered, min_groups=self.cfg["min_vote_groups"]
                )
                fib_fvg = build_fib_fvg_analysis(all_candle_frames)
                save_fib_fvg(fib_fvg)
                smc_price_action = build_smc_price_action(all_candle_frames)
                save_smc_price_action(smc_price_action)
                ma_rsi = build_ma_rsi_analysis(all_candle_frames)
                save_ma_rsi(ma_rsi)
                tracker_snapshot = update_zone_tracker(fib_fvg)
                for zone_event in tracker_snapshot["latest_events"]["events"]:
                    self.audit.write("fib_fvg_zone_event",zone_event)
                    print(
                        f"[FIB/FVG] {zone_event['event']} "
                        f"{zone_event['timeframe']} {zone_event['direction']} "
                        f"{zone_event['low']}-{zone_event['high']}"
                    )
                self._fib_research_counter += 1
                if self._fib_research_counter >= 60 or not self._fib_research_report:
                    self._fib_research_report = build_fib_fvg_research(
                        all_candle_frames
                    )
                    save_fib_fvg_research(self._fib_research_report)
                    self._fib_research_counter = 0
                radar = scan_trade_radar(
                    all_candle_frames, candle_matrix, intelligence, fib_fvg,
                    smc_price_action, ma_rsi
                )
                save_radar(radar)
                late = self._qualify_publication(tick, filtered)
                if late is None:
                    self._history_gate = {"blocked":True,"reason":"Quote expired before standalone publication",
                                          "blocked_timeframes":[]}
                    self.health.data_issue = self._history_gate["reason"]
                    self._history_wait(tick, t0)
                    continue
                filtered, late_blocks, vote_result = late
                export_snapshot = build_export_snapshot(
                    symbol=self.feed.symbol, df_map=all_candle_frames,
                    filtered=filtered, intelligence=intelligence, radar=radar,
                    candle_matrix=candle_matrix, fib_fvg=fib_fvg,
                    public_snapshot=public_snapshot,
                    fib_fvg_tracker=tracker_snapshot,
                    fib_fvg_research=self._fib_research_report,
                    smc_price_action=smc_price_action,
                    ma_rsi=ma_rsi,
                )
                export_snapshot["final_entry_blocks"] = late_blocks
                export_snapshot["history_quality"] = self._history_quality
                export_snapshot["history_signal_gate"] = self._history_gate
                save_export_snapshot(export_snapshot)
                self._intelligence_status_counter += 1
                if self._intelligence_status_counter >= self.cfg["intelligence_status_every"]:
                    print(
                        f"[Intelligence] {intelligence.bias} {intelligence.confidence:.0f}% | "
                        f"Psychology={intelligence.psychology} | Risk={intelligence.risk_state} | "
                        f"Score={intelligence.composite_score:+.1f}"
                    )
                    print(f"[Intelligence] {intelligence.recommended_posture}")
                    self.audit.write("bitcoin_intelligence", intelligence.to_dict())
                    self._intelligence_status_counter = 0
                news_decision = self.news.evaluate(datetime.now(timezone.utc))

                confluence = compute_mtf_confluence(filtered, htf_bias)
                self._print_status(tick, htf_bias, regime, kz_active, kz_name, confluence)

                # Alert grade A/B only
                for tf, patterns in filtered.items():  # noqa: B007 — target name pinned by AST-extraction tests (v3_9_20/v3_9_35)
                    if getattr(self, "_shutdown_requested", False):
                        break
                    for p in patterns:
                        if getattr(self, "_shutdown_requested", False):
                            break
                        if getattr(p, "_grade", "C") in ("A", "B"):
                            with self.dedup.reserve(p) as alert_slot:
                                if alert_slot is None:
                                    continue
                                if vote_result.side != p.signal:
                                    self.audit.write("vote_block", {
                                        "pattern": p.name,
                                        "timeframe": p.timeframe,
                                        "signal": p.signal,
                                        "vote": vars(vote_result),
                                    })
                                    print(
                                        f"VOTE GATE: BLOCKED {p.signal} "
                                        f"— {vote_result.reason}"
                                    )
                                    continue
                                drift = self.drift.evaluate(p.name)
                                if drift.quarantined:
                                    self.audit.write("drift_quarantine", {
                                        "pattern": p.name,
                                        "timeframe": p.timeframe,
                                        "drift": vars(drift),
                                    })
                                    print(
                                        f"DRIFT GATE: BLOCKED {p.name} "
                                        f"— {drift.reason}"
                                    )
                                    continue
                                if news_decision.blocked:
                                    self.audit.write("news_block", {
                                        "pattern": p.name,
                                        "timeframe": p.timeframe,
                                        "reason": news_decision.reason,
                                        "minutes_to_event": news_decision.minutes_to_event,
                                    })
                                    print(
                                        f"NEWS GATE: BLOCKED {p.signal} {p.timeframe} "
                                        f"— {news_decision.reason}"
                                    )
                                    continue
                                plan = self._build_current_plan(p, tick)
                                portfolio_decision = self.portfolio_risk.evaluate(
                                    plan
                                )
                                print(format_signal_report(p, htf_bias, regime,
                                                           kz_active, kz_name))
                                print(format_trade_plan(plan))
                                decision_context = {
                                    "htf_bias": htf_bias,
                                    "regime": regime,
                                    "killzone_active": kz_active,
                                    "killzone_name": kz_name,
                                    "mtf_confluence": confluence,
                                    "spread": tick.get("spread"),
                                    "news_gate": {
                                        "blocked": news_decision.blocked,
                                        "reason": news_decision.reason,
                                    },
                                    "regime_route": [
                                        x for x in route_reasons
                                        if x["pattern"] == p.name
                                        and x["timeframe"] == p.timeframe
                                    ],
                                    "strategy_vote": vars(vote_result),
                                    "entry_lifecycle": getattr(
                                        p, "_lifecycle", {}
                                    ),
                                    "signal_score": {
                                        "value": p.confidence,
                                        "semantics": getattr(
                                            p, "_score_semantics",
                                            "ranking_score_not_probability",
                                        ),
                                        "components": getattr(
                                            p, "_score_components", {}
                                        ),
                                    },
                                    "drift": vars(drift),
                                    "portfolio_risk": vars(portfolio_decision),
                                    "bitcoin_context": btc_context.to_dict() if btc_context else None,
                                    "bitcoin_intelligence": intelligence.to_dict(),
                                    "candle_matrix": candle_matrix.to_dict(),
                                    "fib_fvg_analysis": fib_fvg.to_dict(),
                                    "radar_candidate": next((
                                        row for row in radar.candidates
                                        if row["timeframe"] == p.timeframe
                                        and row["direction"] == p.signal
                                    ), None),
                                    "public_data": {
                                        "mode": public_snapshot.get("mode"),
                                        "online": public_snapshot.get("online"),
                                        "total": public_snapshot.get("total"),
                                        "reference_price": public_snapshot.get("reference_price"),
                                        "broker_deviation_bps": public_snapshot.get("broker_deviation_bps"),
                                        "median_funding_rate_8h": public_snapshot.get("median_funding_rate_8h"),
                                        "median_perp_basis_bps": public_snapshot.get("median_perp_basis_bps"),
                                    },
                                }
                                decision_event_hash = self.audit.signal(
                                    p,
                                    data_timestamp=p.timestamp,
                                    filter_context=decision_context,
                                    trade_plan=plan.to_dict(),
                                )
                                signal_id = self.ledger.record_signal(
                                    self.feed.symbol, p, plan, decision_context
                                )
                                if not plan.approved or not portfolio_decision.allowed:
                                    print(
                                        "PORTFOLIO GATE: BLOCKED — "
                                        f"{portfolio_decision.reason}"
                                    )
                                    continue
                                trade_id, admission = self.portfolio_risk.admit_paper_trade(
                                    signal_id, self.feed.symbol, p, plan,
                                    entry_check=lambda: self._final_entry_check(p, tick),
                                )
                                self.audit.write("paper_admission", {
                                    "signal_id": signal_id, "trade_id": trade_id,
                                    "decision_event_hash": decision_event_hash,
                                    "portfolio_risk": vars(admission),
                                })
                                if not trade_id:
                                    print(f"PORTFOLIO ADMISSION: BLOCKED — {admission.reason}")
                                    continue
                                fire_alert(
                                    p,
                                    sound=self.cfg["alert_sound"],
                                    desktop=self.cfg["alert_desktop"],
                                    webhook=getattr(self, "webhook", None),
                                )
                                alert_slot.commit()
                                if trade_id:
                                    print(
                                        f"[TradeLedger] Opened paper trade "
                                        f"#{trade_id} for tracking"
                                    )

                if self.dash:
                    self.dash.update(
                        tick, filtered, self._account, ctx_map,
                        intelligence.to_dict(), radar.to_dict(),
                        candle_matrix.to_dict(),
                    )

                elapsed = time.perf_counter() - t0
                self.health.cycle(elapsed)
                self._health_counter += 1
                if self._health_counter >= 60:
                    health = self.health.snapshot()
                    self.audit.write("health_snapshot", health)
                    if not health["healthy"]:
                        print(f"[Health] WARNING: {', '.join(health['issues'])}")
                    self._health_counter = 0
                time.sleep(max(0.5, self.cfg["scan_interval"] - elapsed))
                self._scan_errors = 0

            except KeyboardInterrupt:
                self._shutdown()
            except (ValueError, TypeError) as e:
                self.health.data_issue = f"Validation failure: {e}"
                self._history_gate = {"blocked":True,"reason":self.health.data_issue,"blocked_timeframes":[]}
                self._history_wait(tick if isinstance(tick,dict) else {}, t0)
            except Exception as e:
                self._handle_scan_failure(str(e))
                htf_dfs = {}
                time.sleep(5)

    def _print_status(self, tick, htf_bias, regime, kz_active, kz_name, confluence):
        now_pkt = datetime.now().strftime("%H:%M:%S")
        price   = tick.get("bid", 0) if isinstance(tick, dict) else float(tick)
        kz_str  = f"✅{kz_name}" if kz_active else "—"
        print(
            f"[{now_pkt}] ${price:.2f} | "
            f"Bias={confluence.get('bias','?')} "
            f"({confluence.get('buy',0)}B/{confluence.get('sell',0)}S) | "
            f"HTF={htf_bias['bias']}({htf_bias['strength']}) | "
            f"Regime={regime.get('name','?')} | KZ={kz_str}"
        )


def parse_args():
    p = argparse.ArgumentParser(description="BTCUSD Pattern Scanner v4.0")
    p.add_argument("--symbol",     default="BTCUSD")
    p.add_argument("--tfs",        default="M1,M5,M15,M30,H1,H4,D1,W1")
    p.add_argument("--htftfs",     default="H1,H4,D1,W1")
    p.add_argument("--interval",   default=10,  type=int)
    p.add_argument("--minconf",    default=72,  type=float)
    p.add_argument("--mingrade",   default="B")
    p.add_argument("--cooldown",   default=15,  type=int)
    p.add_argument("--no-sound",   action="store_true")
    p.add_argument("--no-desktop", action="store_true")
    p.add_argument("--webhook-url", default="",
                   help="Opt-in https webhook for alerts (off by default; "
                        "credential-bearing URLs are rejected)")
    p.add_argument("--webhook-test", action="store_true",
                   help="Send one test message to --webhook-url and exit "
                        "(0 delivered, 1 delivery failed, 2 missing/invalid URL)")
    p.add_argument("--no-dashboard", action="store_true")
    p.add_argument("--bars",       default=500, type=int)
    p.add_argument("--risk-pct",   default=0.50, type=float,
                   help="Advisory risk per trade as %% of equity")
    p.add_argument("--max-daily-loss-pct", default=2.0, type=float)
    p.add_argument("--max-spread", default=100.0, type=float,
                   help="Absolute maximum BTCUSD spread in quote-price units")
    p.add_argument("--max-spread-bps", default=15.0, type=float,
                   help="Maximum BTCUSD spread in basis points of entry price")
    p.add_argument("--news-calendar", default="data/news_calendar.csv")
    p.add_argument("--news-before", default=30, type=int)
    p.add_argument("--news-after", default=30, type=int)
    p.add_argument("--ledger", default="data/super_agent.db")
    p.add_argument("--paper-expiry-hours", default=24, type=int)
    p.add_argument("--min-vote-groups", default=2, type=int)
    p.add_argument("--drift-min-trades", default=20, type=int)
    p.add_argument("--max-open-risk-pct", default=1.0, type=float)
    p.add_argument("--max-weekly-loss-pct", default=4.0, type=float)
    p.add_argument("--max-consecutive-losses", default=3, type=int)
    p.add_argument("--loss-cooldown-hours", default=2.0, type=float)
    p.add_argument("--max-trades-per-session", default=2, type=int)
    p.add_argument("--max-open-trades", default=2, type=int)
    p.add_argument(
        "--crypto-context", default="data/crypto_context.csv",
        help="Optional timestamped BTC derivatives/ETF/CME context CSV",
    )
    p.add_argument(
        "--crypto-context-max-age-hours", default=6.0, type=float,
        help="Reject optional Bitcoin context older than this many hours",
    )
    p.add_argument(
        "--options-context", default="data/options_context.csv",
        help="Optional timestamped BTC options context CSV",
    )
    p.add_argument(
        "--options-context-max-age-hours", default=36.0, type=float,
        help="Reject optional options context older than this many hours",
    )
    p.add_argument(
        "--no-public-data", action="store_true",
        help="Disable all optional no-key public feeds; MT5 continues normally",
    )
    p.add_argument(
        "--public-data-timeout", default=4.0, type=float,
        help="Per-request timeout for optional public feeds",
    )
    p.add_argument(
        "--enable-asian-studies", action="store_true",
        help="Enable experimental Japanese/ChanLun candidate strategies",
    )
    return p.parse_args()


def run_webhook_test(url, alerter_factory=None):
    """--webhook-test: one test payload via the normal validation
    path. Exit 0 delivered, 1 delivery failed, 2 missing/invalid URL.
    The URL itself is never printed."""
    if not url:
        print("Webhook test: no --webhook-url configured.")
        return 2
    factory = alerter_factory or WebhookAlerter
    try:
        alerter = factory(
            url,
            delivery_log_path=resolve_project_path(
                "data/webhook_deliveries.jsonl"))
    except ValueError:
        print("Webhook test: configured URL is invalid "
              "(https required; credentials in the URL are rejected).")
        return 2
    ok, status = alerter.send_test()
    if ok:
        print(f"Webhook test: delivered (HTTP {status}).")
        return 0
    detail = f"HTTP {status}" if status else "network error"
    print(f"Webhook test: delivery failed ({detail}).")
    return 1


if __name__ == "__main__":
    args   = parse_args()
    if args.webhook_test:
        raise SystemExit(run_webhook_test(args.webhook_url))
    config = {
        "symbol":          args.symbol,
        "timeframes":      args.tfs.split(","),
        "htf_timeframes":  args.htftfs.split(","),
        "scan_interval":   args.interval,
        "min_confidence":  args.minconf,
        "min_grade":       args.mingrade,
        "alert_cooldown":  args.cooldown,
        "alert_sound":     not args.no_sound,
        "alert_desktop":   not args.no_desktop,
        "alert_webhook_url": args.webhook_url,
        "dashboard":       not args.no_dashboard,
        "bars":            args.bars,
        "risk_pct":        args.risk_pct,
        "max_daily_loss_pct": args.max_daily_loss_pct,
        "max_spread":      args.max_spread,
        "max_spread_bps":  args.max_spread_bps,
        "news_calendar":   args.news_calendar,
        "news_minutes_before": args.news_before,
        "news_minutes_after": args.news_after,
        "ledger_path":      args.ledger,
        "paper_trade_expiry_hours": args.paper_expiry_hours,
        "min_vote_groups":  args.min_vote_groups,
        "drift_min_trades": args.drift_min_trades,
        "max_open_risk_pct": args.max_open_risk_pct,
        "max_weekly_loss_pct": args.max_weekly_loss_pct,
        "max_consecutive_losses": args.max_consecutive_losses,
        "loss_cooldown_hours": args.loss_cooldown_hours,
        "max_trades_per_session": args.max_trades_per_session,
        "max_open_trades": args.max_open_trades,
        "enable_asian_studies": args.enable_asian_studies,
        "crypto_context": args.crypto_context,
        "crypto_context_max_age_hours": args.crypto_context_max_age_hours,
        "options_context": args.options_context,
        "options_context_max_age_hours": args.options_context_max_age_hours,
        "public_data_enabled": not args.no_public_data,
        "public_data_timeout": args.public_data_timeout,
    }
    BTCUSDScanner(config=config).start()
