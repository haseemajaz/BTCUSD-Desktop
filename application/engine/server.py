"""
server.py — BTCUSD Pattern Scanner Web Server
Run: python server.py  →  open http://localhost:5000
"""

import threading
import signal
from web_workers import WebWorkers, error_text
from report_validation import validate_report_metrics, event_report_consistency
from journal_insights import normalize_tags, parse_filter_date, validate_note
from alert_visibility import (ALERT_EVENT_TYPES, ALERT_SIDES,
                              ALERT_TIMEFRAMES, DELIVERY_LOG_FILENAME,
                              format_alert_history_csv,
                              format_delivery_csv, read_delivery_log,
                              summarize_audit_events)

_server_stop = threading.Event()
import time
import json
import sys
import copy
import ipaddress
import os
import secrets
import math
from datetime import datetime, timezone, timedelta
from pathlib import Path
from flask import Flask, jsonify, Response, request
from runtime_utils import (
    atomic_json_write,
    strict_json_read,
    strict_json_loads,
    calculate_position_size,
    is_loopback_bind,
    safe_mutation_origin,
    valid_api_token,
    finite_number,
    aware_utc,
)

try:
    from flask_cors import CORS
    CORS_AVAILABLE = True
except ImportError:
    CORS_AVAILABLE = False

try:
    from mt5_feed import MT5Feed
    from patterns import scan_all
    from playbook_strategies import detect_playbooks
    MT5_AVAILABLE = True
except ImportError:
    MT5_AVAILABLE = False

try:
    # Availability probe: the names are re-imported locally where used; this
    # import exists to prove the backtest module exposes them (Round 75).
    from backtest import run_backtest, detect_regime, confluence_score, RESULTS_FILE  # noqa: F401
    BACKTEST_AVAILABLE = True
except ImportError:
    BACKTEST_AVAILABLE = False

from signal_lifecycle import partition_entry_candidates, partition_live_signals, TIMEFRAME_SECONDS
from live_history import collect_live_histories, history_signal_gate, frame_fingerprint, capture_feed_identity, require_feed_identity
from live_safety import validate_live_quote, publication_readiness, evidence_freshness
from candle_matrix import (
    build_candle_matrix, filter_signal_map, save_candle_matrix,
)
from regime_router import RegimeRouter
from strategy_voter import vote
from news_gate import NewsGate
from trade_radar import scan_trade_radar, save_radar
from fib_fvg_analysis import build_fib_fvg_analysis, save_fib_fvg
from analysis_export import (
    build_export_snapshot, export_latest_to_desktop, save_export_snapshot,
)
from fib_fvg_tracker import update_zone_tracker
from fib_fvg_research import build_fib_fvg_research, save_fib_fvg_research
from smc_price_action import build_smc_price_action, save_smc_price_action
from ma_rsi_analysis import build_ma_rsi_analysis, save_ma_rsi

# Round 77: the logger must exist BEFORE the database guard below —
# Round 76's print->log conversion used it inside the fallback while it
# was still defined afterwards, so a database failure crashed the
# import with NameError instead of degrading to DB_AVAILABLE = False.
from logutil import get_logger

log = get_logger(__name__)

try:
    from database import (
        init_db, save_setup, save_all_signal, setup_already_fired,
        resolve_pending_via_ticks, save_tick,
        get_backtest_analytics, get_db_stats,
        export_to_json
    )
    DB_AVAILABLE = True
    init_db()
except Exception as _db_err:
    DB_AVAILABLE = False
    log.info(f"[DB] Warning: {_db_err}")

from _version import __version__ as APP_VERSION  # single source: engine/_version.py
try:
    from _build import BUILD_LABEL  # stamped by scripts/build_release.py
except ImportError:  # pragma: no cover - stamp module ships with the engine
    BUILD_LABEL = "dev"

# Round 76 (Step 2): broad-except sites that intentionally continue must
# still be countable, so a silently degrading subsystem is visible in the
# system-status payload instead of vanishing.
_SWALLOWED_EXCEPTIONS: dict = {}


def _note_swallowed(site: str) -> None:
    _SWALLOWED_EXCEPTIONS[site] = _SWALLOWED_EXCEPTIONS.get(site, 0) + 1


def _effective_config() -> dict:
    """Resolved configuration snapshot (Round 76): values that are safe to
    show — token/origin appear as booleans, never as values."""
    return {
        "version": APP_VERSION,
        "build": BUILD_LABEL,
        "bind_host": os.environ.get("BTCUSD_BIND_HOST", "127.0.0.1"),
        "port": os.environ.get("BTCUSD_PORT", "5000"),
        "data_dir": str(DATA_DIR),
        "symbol": "BTCUSD",
        "scan_interval_s": SCAN_INTERVAL,
        "bars_to_fetch": BARS_TO_FETCH,
        "api_token_configured": bool(api_token),
        "cors_origin_configured": bool(cors_origin),
    }
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
cors_origin = os.environ.get("BTCUSD_CORS_ORIGIN", "").strip()
api_token = os.environ.get("BTCUSD_API_TOKEN", "")
if CORS_AVAILABLE and cors_origin:
    CORS(app, origins=[cors_origin])

# Round 77: the standalone __main__ entry sets a per-process local
# mutation token. Mutations that arrive WITHOUT a browser Origin
# (curl, scripts, other local processes) must present it; browser
# flows (Origin present) and desktop mode (DesktopHost's cookie gate)
# are unaffected. It stays None under the test client and in desktop
# mode — DesktopHost uses its own make_server, never this entry.
_local_mutation_token = None

# Round 77: CSP violation reports finally have somewhere to go.
_CSP_REPORTS = {"count": 0, "last": []}


def _public_error(exc) -> str:
    """Error text for API responses without absolute filesystem paths."""
    msg = str(exc)
    for base in (str(DATA_DIR), str(BASE_DIR)):
        msg = msg.replace(base, "<app>")
    return msg

# ── Live scanner state ────────────────────────────────────────
state = {
    "price": 0.0, "bid": 0.0, "ask": 0.0, "spread": 0.0,
    "change": None, "change_pct": None,
    "change_reference": None, "change_reference_ready": False, "change_period": "previous closed D1 candle",
    "timestamp": "", "account": {}, "signals": [],
    "candles": {}, "scan_count": 0,
    "last_scan_epoch": 0.0, "scan_duration_ms": 0,
    "timeframes_ready": 0, "history_quality": {}, "history_signal_gate": {},
    "radar": {}, "candle_matrix": {},
    "fib_fvg": {},
    "fib_fvg_events": {}, "fib_fvg_research": {},
    "smc_price_action": {},
    "ma_rsi": {},
    "signal_scoring": {
        "semantics": "ranking_score_not_probability",
        "derived_probability_enabled": False,
        "independent_group_confluence": True,
    },
    "mtf_confluence": {},
    "connected": False, "transport_connected": None, "error": "", "diag": {},
    "publication_state": "STARTING", "last_success_monotonic": None, "quote_time_utc": None,
}
state_lock = threading.Lock()

# Dedicated BTCUSD chart cache.  Keeping the 500-bar terminal history outside
# /api/state avoids making the existing dashboard poll a multi-megabyte payload.
terminal_cache = {
    "symbol": "BTCUSD",
    "updated_utc": None,
    "timeframes": {},
}
terminal_lock = threading.Lock()

# Display-only cache is deliberately separate from execution authorization.
workspace_lock = threading.RLock()
workspace_cache = None
workspace_last_saved = 0.
paper_health = {"running": False, "error": "", "message": "Paper service starting"}
paper_health_lock = threading.Lock()


paper_book_instance = None
paper_book_owner_lock = threading.Lock()


def _get_paper_book():
    """One initialized path-owner per process; connections remain per operation.

    A vanished established file must surface as an error, not rerun schema
    creation and masquerade as an empty, successful history response.
    """
    global paper_book_instance
    from paper_book import PaperBook
    path=(DATA_DIR/"paper-auto.sqlite3").resolve()
    with paper_book_owner_lock:
        if paper_book_instance is None or paper_book_instance.path.resolve()!=path:
            book=PaperBook(path)  # Never cache a failed initialization.
            paper_book_instance=book
        return paper_book_instance


def _remember_workspace():
    global workspace_cache, workspace_last_saved
    snapshot, gate = _capture_publication()
    if not gate["ready"]:return
    with terminal_lock:
        chart_symbol=terminal_cache.get("symbol")
        bars = {tf:copy.deepcopy(rows[-180:]) for tf,rows in terminal_cache["timeframes"].items()}
    packet = {"symbol":snapshot.get("symbol","BTCUSD"), "price":snapshot.get("price"),
        "bid":snapshot.get("bid"),"ask":snapshot.get("ask"),"quote_time_utc":snapshot.get("quote_time_utc"),
        "candles":bars,"saved_utc":datetime.now(timezone.utc).isoformat(),"display_only":True}
    try:
        if chart_symbol!=packet["symbol"]:raise ValueError("Display chart source changed; previous cache retained")
        _validate_saved_workspace(packet)
    except (TypeError,ValueError) as exc:
        with state_lock:state.setdefault("diag",{})["display_cache_error"]=error_text(exc)
        return
    with workspace_lock:
        # A blocked/replaced/expired publication cannot overwrite last-good UI.
        # This is a final bounded check, not atomic authorization of later work.
        if not _finish_publication(snapshot,gate)["ready"]:return
        workspace_cache = packet
        if time.monotonic()-workspace_last_saved >= 60 or workspace_last_saved==0:
            try:
                atomic_json_write(DATA_DIR/"last-good-workspace.json",packet)
                workspace_last_saved=time.monotonic()
                with state_lock:state.setdefault("diag",{}).pop("display_cache_error",None)
            except (OSError,ValueError) as exc:
                with state_lock:state.setdefault("diag",{})["display_cache_error"]=error_text(exc)


def _paper_loop(stop_event=None):
    event=_server_stop if stop_event is None else stop_event
    book=None
    try:
        while not event.is_set():
            try:
                if book is None:book=_get_paper_book()
                snapshot,initial=_capture_publication_light()
                ready=initial["ready"] and _finish_publication(snapshot,initial)["ready"]
                processed=book.process(snapshot) if ready else False
                with paper_health_lock:
                    # A blocked/duplicate scan has not proved storage recovered.
                    # Preserve a prior fault until successful processing does so.
                    if processed or not paper_health.get("error"):
                        paper_health.update(running=True,error="",message="Monitoring fresh quotes" if processed else "Waiting for a fresh completed scan; history retained")
            except Exception as exc:
                with paper_health_lock:paper_health.update(running=False,error=error_text(exc),message="Paper service paused; storage/data error")
            if event.wait(1):break
    finally:
        with paper_health_lock:paper_health.update(running=False,message="Paper service stopped; history saved")


@app.route("/workspace")
def workspace_page():
    return Response(_read_text_cached(BASE_DIR/"workspace.html"),mimetype="text/html")


@app.route("/api/paper/history")
def api_paper_history():
    try:
        for name in ("limit","offset","selected_id","outcome","q","setup","timeframe","from","to","tag"):
            if len(request.args.getlist(name))>1:raise ValueError("Duplicate page parameter")
        limit=int(request.args.get("limit","50"));offset=int(request.args.get("offset","0"))
        if not 1<=limit<=200 or not 0<=offset<=10000000:raise ValueError("Invalid page range")
        outcome=request.args.get("outcome","ALL")
        if outcome not in ('ALL','OPEN','WIN','LOSS','INCONCLUSIVE'):raise ValueError('Invalid outcome filter')
        raw_id=request.args.get("selected_id")
        if raw_id is not None and (not raw_id.isascii() or not raw_id.isdecimal() or not 1<=len(raw_id)<=19 or raw_id.startswith('0')):
            raise ValueError("Invalid selected trade ID")
        selected_id=int(raw_id) if raw_id is not None else None
        if selected_id is not None and selected_id>9223372036854775807:raise ValueError("Invalid selected trade ID")
        # Journal-review filters are validated here so a bad filter is a
        # 400, while a corrupt record from history() stays a 503.
        for name in ("q","setup"):
            if len(request.args.get(name,""))>120:raise ValueError("Invalid journal filter")
        if request.args.get("timeframe","") not in ("","M1","M5","M15","M30","H1","H4","D1","W1"):
            raise ValueError("Invalid journal timeframe filter")
        tag_values=normalize_tags(request.args.get("tag",""))
        if len(tag_values)>1:raise ValueError("Invalid journal tag filter")
        date_from=parse_filter_date(request.args.get("from") or None,"from")
        date_to=parse_filter_date(request.args.get("to") or None,"to")
        if date_from and date_to and date_from>date_to:raise ValueError("Journal date range is reversed")
    except ValueError as exc:return jsonify(error=str(exc)),400
    try:
        data=_get_paper_book().history(limit=limit,offset=offset,selected_id=selected_id,outcome=outcome,
            query=request.args.get("q",""),setup=request.args.get("setup",""),
            timeframe=request.args.get("timeframe",""),
            date_from=date_from,date_to=date_to,
            tag=tag_values[0] if tag_values else "")
        with paper_health_lock:data["service"]=dict(paper_health)
        return jsonify(data)
    except Exception as exc:return jsonify(error="Paper history unavailable: "+error_text(exc)),503


@app.route("/api/paper/journal", methods=["POST"])
def api_paper_journal():
    """Round 92/93: edit one paper trade's journal note/tags.
    Partial: an absent or null field is unchanged, explicit empty
    clears. Paper store only; bad input 400, unknown trade 404,
    corrupt store 503."""
    payload=request.get_json(silent=True)
    if not isinstance(payload,dict):
        return jsonify(error="JSON object required"),400
    if set(payload)-{"id","note","tags"}:
        return jsonify(error="Unknown journal field"),400
    trade_id=payload.get("id")
    if type(trade_id) is not int or not 1<=trade_id<=9223372036854775807:
        return jsonify(error="Invalid trade ID"),400
    try:
        note=(validate_note(payload["note"])
              if payload.get("note") is not None else None)
        tags=(normalize_tags(payload["tags"])
              if payload.get("tags") is not None else None)
    except ValueError as exc:
        return jsonify(error=str(exc)),400
    try:
        trade=_get_paper_book().update_journal(trade_id,note=note,tags=tags)
    except LookupError:
        return jsonify(error="Paper trade not found"),404
    except ValueError as exc:
        return jsonify(error="Paper journal unavailable: "+error_text(exc)),503
    except Exception as exc:
        return jsonify(error="Paper journal unavailable: "+error_text(exc)),503
    return jsonify(ok=True,trade=trade)


def _bounded_limit_arg(default, maximum):
    """One optional ?limit= argument, strictly bounded (400 on abuse)."""
    values = request.args.getlist("limit")
    if len(values) > 1:
        raise ValueError("Duplicate limit parameter")
    if not values:
        return default
    raw = values[0]
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 3:
        raise ValueError("Invalid limit parameter")
    limit = int(raw)
    if not 1 <= limit <= maximum:
        raise ValueError("Invalid limit parameter")
    return limit


def _format_arg():
    """One optional ?format=json|csv argument (400 on abuse)."""
    values = request.args.getlist("format")
    if len(values) > 1:
        raise ValueError("Duplicate format parameter")
    fmt = values[0] if values else "json"
    if fmt not in ("json", "csv"):
        raise ValueError("Invalid format parameter")
    return fmt


@app.route("/api/webhook/status")
def api_webhook_status():
    """Round 93: persisted webhook delivery log (scanner-owned).
    Time/outcome/status/kind only — the URL is never stored or
    exposed; configuration lives in the scanner process."""
    try:
        limit = _bounded_limit_arg(50, 200)
        fmt = _format_arg()
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    try:
        data = read_delivery_log(DATA_DIR / DELIVERY_LOG_FILENAME,
                                 limit=limit)
    except OSError as exc:
        return jsonify(error="Webhook status unavailable: "
                       + _public_error(exc)), 503
    if fmt == "csv":
        return Response(format_delivery_csv(data), mimetype="text/csv",
                        headers={"Content-Disposition":
                                 "attachment; filename="
                                 "BTCUSD-webhook-deliveries.csv"})
    data["note"] = ("Persisted delivery outcomes from the scanner "
                    "process; the webhook URL is never stored.")
    return jsonify(data)


@app.route("/api/alerts/history")
def api_alerts_history():
    """Round 93/95: alert history from the hash-chained audit log,
    verified before display and reduced to allowlisted fields.
    Optional event_type/side/timeframe filters (allowlisted values
    only) compose with limit and format; bad filters are 400,
    a corrupt chain stays 503."""
    try:
        limit = _bounded_limit_arg(50, 200)
        fmt = _format_arg()
        filters = {}
        for name, allowed in (("event_type", ALERT_EVENT_TYPES),
                              ("side", ALERT_SIDES),
                              ("timeframe", ALERT_TIMEFRAMES)):
            values = request.args.getlist(name)
            if len(values) > 1:
                raise ValueError(f"Duplicate {name} parameter")
            value = values[0] if values else ""
            if value and value not in allowed:
                raise ValueError(f"Invalid alert {name} filter")
            filters[name] = value
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    try:
        from audit_log import AuditLogger
        rows = AuditLogger(DATA_DIR / "audit_events.jsonl").load_verified()
        alerts = summarize_audit_events(rows, limit=limit, **filters)
    except Exception as exc:
        return jsonify(error="Alert history unavailable: "
                       + _public_error(exc)), 503
    if fmt == "csv":
        return Response(
            format_alert_history_csv(alerts, verified_rows=len(rows),
                                     filters=filters),
            mimetype="text/csv",
            headers={"Content-Disposition":
                     "attachment; filename=BTCUSD-alert-history.csv"})
    return jsonify(alerts=alerts,
                   verified_rows=len(rows),
                   filters=filters,
                   note="Allowlisted alert decisions from the verified "
                        "audit chain; not a raw payload dump.")


@app.route("/api/paper/equity")
def api_paper_equity():
    if len(request.args.getlist("range"))>1:
        return jsonify(error="Duplicate range parameter"),400
    if len(request.args.getlist("format"))>1:
        return jsonify(error="Duplicate format parameter"),400
    range_name=request.args.get("range","session")
    if range_name not in ("session","week","all"):
        return jsonify(error="Invalid equity range"),400
    fmt=request.args.get("format","json")
    if fmt not in ("json","csv"):
        return jsonify(error="Invalid equity format"),400
    try:
        book=_get_paper_book()
        if fmt=="csv":
            # Round 93: full-series export, explicit row count in the
            # file itself; no silent cap.
            return Response(book.equity_csv(range_name),
                            mimetype="text/csv",
                            headers={"Content-Disposition":
                                     "attachment; filename="
                                     f"BTCUSD-paper-equity-{range_name}.csv"})
        return jsonify(book.equity_series(range_name))
    except Exception as exc:
        return jsonify(error="Paper equity unavailable: "+error_text(exc)),503


def _validate_saved_workspace(packet):
    """Validate untrusted persisted display data before retaining it in memory.

    Reference-only: even a valid cache is never loaded into publication state.
    A rejected file is retried next poll so a consistent restored file can recover.
    """
    def stamp(value):
        if not isinstance(value,str):raise ValueError("Saved display timestamp missing")
        return aware_utc(datetime.fromisoformat(value),"Saved display timestamp")
    if (not isinstance(packet,dict) or packet.get("display_only") is not True
        or not isinstance(packet.get("symbol"),str) or not packet["symbol"].strip()
        or not finite_number(packet.get("price")) or packet["price"]<=0):
        raise ValueError("Saved display cache has invalid identity/price")
    stamp(packet.get("quote_time_utc"))
    candles=packet.get("candles")
    if not isinstance(candles,dict):raise ValueError("Saved display candles missing")
    for tf,rows in candles.items():
        if tf not in TIMEFRAME_SECONDS or not isinstance(rows,list) or len(rows)>1000:
            raise ValueError("Saved display timeframe invalid")
        prior=None
        for row in rows:
            if not isinstance(row,dict) or any(not finite_number(row.get(k)) or row[k]<=0 for k in ("o","h","l","c")):
                raise ValueError("Saved display candle invalid")
            t=stamp(row.get("t"))
            if (prior is not None and t<=prior) or row["l"]>min(row["o"],row["c"]) or row["h"]<max(row["o"],row["c"]):
                raise ValueError("Saved display candle order/geometry invalid")
            prior=t


@app.route("/api/workspace")
def api_workspace():
    global workspace_cache
    snapshot,gate=_capture_publication()
    cache_error=snapshot.get("diag",{}).get("display_cache_error", "")
    with workspace_lock:
        if workspace_cache is None:
            try:
                packet=strict_json_read(DATA_DIR/"last-good-workspace.json")
                _validate_saved_workspace(packet)
                workspace_cache=packet
            except FileNotFoundError:pass  # Normal first launch; no saved display yet.
            except (OSError,ValueError) as exc:cache_error=error_text(exc)
        display=copy.deepcopy(workspace_cache)
    with paper_health_lock:paper=dict(paper_health)
    transport=(snapshot.get("transport_connected") if snapshot.get("transport_connected") is not None else snapshot.get("connected")) is True
    transport_state="CONNECTED" if transport else "DISCONNECTED" if snapshot.get("transport_connected") is False else "UNKNOWN"
    phase=snapshot.get("publication_state","STARTING")
    gate=_finish_publication(snapshot,gate)
    matches=bool(display and display.get("symbol")==snapshot.get("symbol") and display.get("quote_time_utc")==snapshot.get("quote_time_utc"))
    return jsonify(version=APP_VERSION,display=display,display_only=not(gate["ready"] and matches),publication_gate=gate,
        connection={"transport_connected":transport,"transport_state":transport_state,"analysis_ready":gate["ready"],"phase":phase,
            "label":"Current analysis" if gate["ready"] else "Refreshing analysis" if transport and phase=="BUILDING" else "Analysis delayed" if transport else "Connection unverified" if transport_state=="UNKNOWN" else "Reconnecting in background",
            "error":snapshot.get("error", ""),"retry":snapshot.get("diag",{}).get("retry_count",0),
            "retry_in_seconds":snapshot.get("diag",{}).get("retry_in_seconds")},
        paper=paper,storage={"display_cache_error":cache_error},
        execution={"mode":"MT5 DEMO · opt-in only","real_enabled":False})


# ── Backtest state ────────────────────────────────────────────
bt_state = {
    "running":  False,
    "progress": 0,        # 0-100
    "step":     "idle",   # idle / loading / scanning / analyzing / done / error
    "message":  "Not started",
    "error":    "",
    "results":  None,
}
bt_lock = threading.RLock()
# Increment on each accepted run, including runs that subsequently fail startup.
_bt_run_generation = 0

TIMEFRAMES    = ["M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1"]
SCAN_INTERVAL = 8


# ── Response integrity and browser safety headers ────────────
def _remote_is_loopback(remote_addr):
    """True only for a syntactically valid loopback remote address."""
    try:
        return ipaddress.ip_address(remote_addr or "").is_loopback
    except ValueError:
        return False


@app.before_request
def protect_mutating_api():
    """Make preflight side-effect free and protect every mutating API."""
    if request.method == "OPTIONS" and request.path.startswith("/api/"):
        return app.make_default_options_response()
    # Round 77: DNS-rebinding guard — an /api/ request whose Host is not
    # loopback is only legitimate as a token-authenticated remote call.
    if request.path.startswith("/api/"):
        host_name = (request.host or "").split(":")[0].strip().strip("[]").lower()
        if host_name and host_name not in {"127.0.0.1", "localhost", "::1"}:
            supplied = request.headers.get("X-BTCUSD-API-Token", "")
            if not api_token or not valid_api_token(api_token, supplied):
                return jsonify({"error": "Host not allowed"}), 403
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        # Round 75: API reads were previously open to any client that could
        # reach a non-loopback bind. Loopback readers (the desktop app and a
        # local browser) are unaffected; remote readers must present the API
        # token, and fail closed when no token is configured.
        # Round 77: the gate covers pages/assets too, not only /api/.
        if request.method in {"GET", "HEAD"} \
                and not _remote_is_loopback(request.remote_addr):
            supplied = request.headers.get("X-BTCUSD-API-Token", "")
            if not api_token or not valid_api_token(api_token, supplied):
                return jsonify({"error": "Valid API token required for remote access"}), 401
        return None
    if not request.path.startswith("/api/"):
        return None
    if api_token:
        supplied = request.headers.get("X-BTCUSD-API-Token", "")
        if not valid_api_token(api_token, supplied):
            return jsonify({"error": "Valid API token required"}), 401
    origin = request.headers.get("Origin") or ""
    # Round 77: in standalone mode (server run as __main__, no
    # configured token), a mutation with NO Origin is a local process,
    # not a browser — it must present the per-process local token
    # printed at startup. The token is generated in __main__ only;
    # serve() deliberately stays side-effect-free.
    if not origin and _local_mutation_token is not None:
        supplied = request.headers.get("X-BTCUSD-API-Token", "")
        if not valid_api_token(_local_mutation_token, supplied):
            return jsonify({"error": "Local mutation token required "
                                     "(see the server startup log)"}), 401
    if not safe_mutation_origin(origin, request.host_url, cors_origin):
        return jsonify({"error": "Cross-origin mutation rejected"}), 403
    if _server_stop.is_set():
        return jsonify({"error": "Web server stopping or stopped"}), 503
    return None


@app.post("/csp-report")
def csp_report():
    """Collect CSP violation reports (Round 77).

    Round 75 shipped the report-only policy with no reporting endpoint,
    so 'enforce once reports are reviewed' had no data source. Reports
    are counted and the last few directive/URI pairs kept for the
    system-status payload; nothing else is stored.
    """
    try:
        payload = request.get_json(force=False, silent=True)
        reports = payload if isinstance(payload, list) else [payload]
        for item in reports:
            if not isinstance(item, dict):
                continue
            body = item.get("csp-report") if isinstance(item.get("csp-report"), dict) else item
            # Round 78: the endpoint is unauthenticated by design
            # (browsers send reports without credentials), so only
            # bodies carrying at least one recognised report key are
            # counted — arbitrary junk POSTs must not inflate the
            # count or rotate the last-5 window.
            if not any(key in body for key in (
                    "violated-directive", "effective-directive",
                    "blocked-uri", "document-uri")):
                continue
            _CSP_REPORTS["count"] += 1
            _CSP_REPORTS["last"] = (_CSP_REPORTS["last"] + [{
                "directive": str(body.get("violated-directive", ""))[:80],
                "blocked": str(body.get("blocked-uri", ""))[:120],
            }])[-5:]
    except Exception:
        pass  # a malformed report must never error the app
    return "", 204


@app.after_request
def harden_response(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Permissions-Policy"] = (
        "camera=(), microphone=(), geolocation=(), payment=()"
    )
    if response.mimetype == "text/html":
        # Round 75: CSP in report-only mode first — it records violations
        # without breaking the inline-heavy pages; enforcement is a later
        # step once the reports have been reviewed.
        response.headers["Content-Security-Policy-Report-Only"] = (
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "connect-src 'self'; font-src 'self' data:; object-src 'none'; "
            "base-uri 'self'; frame-ancestors 'self'; report-uri /csp-report"
        )
    if request.path.startswith("/api/") or request.path in ("/publication-guard.js", "/backtest-shared.js", "/theme-shared.js"):
        response.headers["Cache-Control"] = "no-store, max-age=0"
    return response


# ── Static text cache (Round 75) ─────────────────────────────
# Pages and vendor scripts were re-read from disk on every request (up to
# ~230 KB per hit). Cache the decoded text keyed by (mtime_ns, size); any
# edit invalidates naturally on the next stat.
_page_cache = {}
_page_cache_lock = threading.Lock()


def _read_text_cached(path):
    stat = path.stat()  # raises OSError exactly like read_text did
    stamp = (stat.st_mtime_ns, stat.st_size)
    with _page_cache_lock:
        hit = _page_cache.get(path)
        if hit is not None and hit[0] == stamp:
            return hit[1]
    text = path.read_text(encoding="utf-8")
    with _page_cache_lock:
        _page_cache[path] = (stamp, text)
    return text


@app.route("/backtest-shared.js")
def backtest_shared_script():
    """Serve the fixed shared backtest helpers, never arbitrary paths."""
    try:
        return Response(_read_text_cached(BASE_DIR / "backtest_shared.js"),
                        mimetype="application/javascript")
    except OSError:
        return Response("/* Backtest helpers unavailable. */", status=503,
                        mimetype="application/javascript")


@app.route("/theme-shared.js")
def theme_shared_script():
    """Serve the fixed shared theme core, never arbitrary paths."""
    try:
        return Response(_read_text_cached(BASE_DIR / "theme_shared.js"),
                        mimetype="application/javascript")
    except OSError:
        return Response("/* Theme core unavailable. */", status=503,
                        mimetype="application/javascript")


@app.route("/publication-guard.js")
def publication_guard_script():
    """Serve the fixed browser publication contract, never arbitrary paths."""
    try:
        return Response(_read_text_cached(BASE_DIR / "publication_guard.js"),
                        mimetype="application/javascript")
    except OSError:
        return Response("/* Publication guard unavailable: interfaces fail closed. */", status=503,
                        mimetype="application/javascript")


@app.route("/assets/chart-4.4.1.umd.js")
def local_research_chart_script():
    """Serve only the pinned local research-chart dependency."""
    try:
        return Response(_read_text_cached(BASE_DIR / "vendor" / "chart-4.4.1.umd.js"),
                        mimetype="application/javascript")
    except OSError:
        return Response("/* Local chart library unavailable. */", status=503,
                        mimetype="application/javascript")


# ── Pages ─────────────────────────────────────────────────────
@app.route("/")
def index():
    try:
        return _read_text_cached(BASE_DIR / "dashboard.html")
    except FileNotFoundError:
        return "<h2>dashboard.html not found in this folder</h2>", 404

@app.route("/backtest")
def backtest_page():
    try:
        return _read_text_cached(BASE_DIR / "backtest.html")
    except FileNotFoundError:
        return "<h2>backtest.html not found</h2>", 404


@app.route("/radar")
def radar_page():
    try:
        return _read_text_cached(BASE_DIR / "radar.html")
    except FileNotFoundError:
        return "<h2>radar.html not found</h2>", 404


@app.route("/terminal")
@app.route("/btcusd-terminal")
def btcusd_terminal_page():
    try:
        return _read_text_cached(BASE_DIR / "market_terminal.html")
    except FileNotFoundError:
        return "<h2>market_terminal.html not found</h2>",404


# ── Live scanner API ─────────────────────────────────────────
def daily_price_change(current, daily_frame):
    """Unavailable daily evidence is not evidence of a zero price change."""
    if daily_frame is None or not len(daily_frame) or "Close" not in daily_frame:
        return None, None, None
    reference = daily_frame.iloc[-1]["Close"]
    if not finite_number(reference) or reference <= 0 or not finite_number(current) or current <= 0:
        return None, None, None
    change = float(current) - float(reference)
    pct = change / float(reference) * 100
    if not finite_number(change) or not finite_number(pct):
        return None, None, None
    return float(reference), change, pct


def _publication_gate(snapshot=None):
    if snapshot is None:
        with state_lock:
            snapshot = copy.deepcopy(state)
    gate = publication_readiness(snapshot, max_age=max(SCAN_INTERVAL*3,15))
    if _server_stop.is_set():
        gate.update(ready=False,phase="BLOCKED",reason="Web server stopping or stopped")
    return gate


def _capture_publication():
    """Capture the state used to authorize a bounded read/compute operation."""
    with state_lock:
        snapshot = copy.deepcopy(state)
    return snapshot, _publication_gate(snapshot)


# Payload keys the paper book never reads (per-timeframe candles and
# the analysis packets) — the bulk of the published state's size.
_HEAVY_PAYLOAD_KEYS = ("candles", "radar", "candle_matrix", "fib_fvg",
                       "fib_fvg_events", "fib_fvg_research",
                       "smc_price_action", "ma_rsi")


def _capture_publication_light():
    """Paper-loop capture without the heavy analysis payloads.

    Round 77: _paper_loop ran a full-state deepcopy every second, but
    PaperBook.process reads only the publication scalars, the account
    and quote fields, diag.final_vote and the signals list. The heavy
    payloads are replaced with empty dicts; publication_readiness and
    _finish_publication never look at them.
    """
    with state_lock:
        snapshot = {key: ({} if key in _HEAVY_PAYLOAD_KEYS else copy.deepcopy(value))
                    for key, value in state.items()}
    return snapshot, _publication_gate(snapshot)


def _finish_publication(snapshot, initial):
    """Do not combine data read under one cycle with a later cycle's permission.

    This is request-local validation, not a cross-file transaction or a promise
    that the scanner cannot change state after this final check.
    """
    if not initial["ready"]:
        return initial
    keys = ("connected", "publication_state", "last_success_monotonic", "quote_time_utc")
    with state_lock:
        current = {key: state.get(key) for key in keys}
    final = _publication_gate(current)
    if any(snapshot.get(key) != current.get(key)
           for key in ("last_success_monotonic", "quote_time_utc")):
        final = {**final, "ready": False, "phase": "CHANGED",
                 "reason": "Publication cycle changed during request; retry current analysis"}
    return final


def _live_signal_rows(snapshot):
    if not _publication_gate(snapshot)["ready"]:
        return []
    now = datetime.now(timezone.utc)
    rows = []
    for sig in snapshot.get("signals", []):
        try:
            expiry = datetime.fromisoformat(sig["expires_utc"])
            if expiry.tzinfo is not None and expiry.utcoffset() is not None and now<=expiry:
                rows.append(sig)
        except (KeyError,TypeError,ValueError):
            continue
    return rows


def _block_live_publication(reason):
    with state_lock:
        state["publication_state"] = "BLOCKED"
        state["connected"] = False
        state["signals"] = []
        state["error"] = str(reason)[:240]


def _wait_for_stop(seconds, stop_event=None):
    return bool((_server_stop if stop_event is None else stop_event).wait(seconds))


def _worker_failure(name, message):
    with state_lock:
        if not isinstance(state.get("diag"),dict):
            state["diag"] = {}
        state["diag"][f"{name}_worker_error"] = message[:240]
    if name in {"backtest", "backtest_startup"}:
        _bt_error(message)
    if name in {"scanner", "scanner_cleanup", "startup"}:
        _block_live_publication(f"{name} worker failure: {message}")


def _auto_export_loop(stop_event=None):
    event = _server_stop if stop_event is None else stop_event
    while not _wait_for_stop(3600,event):
        try:
            # Use the throwing primitive; the legacy convenience wrapper hides
            # export errors and cannot supply trustworthy worker diagnostics.
            export_to_json()
            with state_lock:
                state.setdefault("diag",{}).pop("export_worker_error",None)
        except Exception as exc:
            _worker_failure("export",error_text(exc))


def _connect_web_feed(feed, event):
    """Retry recoverable native startup/reinitialization failures until stopped.

    This obtains an IPC lease only. No current quote, analysis or execution
    permission is granted by connect() returning true.
    """
    attempts = 0
    while not event.is_set():
        try:
            if feed.connect():
                return not event.is_set()
            reason = "MT5 terminal is unavailable"
        except Exception as exc:
            reason = error_text(exc)
        attempts += 1
        delay = min(30, 5 * 2 ** min(attempts - 1, 3))
        _block_live_publication("MT5 connection pending: " + reason)
        with state_lock:
            state["transport_connected"] = None
            state.setdefault("diag", {}).update(
                mt5_connected=False, retry_count=attempts,
                retry_in_seconds=delay, last_attempt=datetime.now().strftime("%H:%M:%S"))
        log.info(f"[Scanner] Connection attempt {attempts} failed: {reason}; retry in {delay}s")
        if _wait_for_stop(delay, event):
            return False
    return False


def _web_feed_failure(feed, reason, errors, stop_event=None):
    event = _server_stop if stop_event is None else stop_event
    _block_live_publication(reason)
    errors += 1
    observed_transport = None
    probe = getattr(feed,"transport_status",None)
    if callable(probe):
        try:observed_transport=probe() is True
        except Exception:_note_swallowed("transport_probe")
    with state_lock:
        state["transport_connected"] = observed_transport

        state.setdefault("diag",{}).update(mt5_connected=observed_transport is True,retry_count=errors,
            retry_in_seconds=5 if errors>=5 and observed_transport is not False else 3,last_attempt=datetime.now().strftime("%H:%M:%S"))
    log.info(f"[Scanner] Feed error #{errors}: {reason}")
    # A broker-server outage is not a broken IPC lease. ensure_connected()
    # already repairs missing native metadata; do not repeatedly shut down a
    # healthy terminal while its own broker recovery is in progress.
    if errors >= 5 and observed_transport is not False and not event.is_set():
        log.info("[Scanner] Reconnecting MT5...")
        feed.disconnect()
        if not _wait_for_stop(5,event):
            feed.connect()
        errors = 0
    return errors


@app.route("/api/state")
def api_state():
    with state_lock:
        snapshot = copy.deepcopy(state)
    gate = _publication_gate(snapshot)
    snapshot["publication_gate"] = gate
    snapshot["signals"] = _live_signal_rows(snapshot)
    return jsonify(snapshot)

@app.route("/api/ping")
def ping():
    return jsonify({"ok": True, "time": datetime.now().isoformat(),
                    "mt5": MT5_AVAILABLE, "backtest": BACKTEST_AVAILABLE})

def _history_annotated_packet(path):
    """Keep cached packet provenance explicit while live history is quarantined."""
    snapshot, initial = _capture_publication()
    packet = strict_json_read(path)
    quality = snapshot.get("history_quality", {})
    gate = snapshot.get("history_signal_gate", {})
    ready_frames = snapshot.get("timeframes_ready", 0)
    publication = _finish_publication(snapshot, initial)
    evidence = evidence_freshness(packet, historical=Path(path).name=="latest_fib_fvg_research.json")
    packet["evidence_freshness"] = evidence
    packet["publication_gate"] = publication
    if quality:
        packet["history_quality"] = quality
        packet["history_signal_gate"] = gate
        packet["analysis_degraded"] = bool(gate.get("blocked"))
    if not publication["ready"] or not evidence["ready"] or (quality and ready_frames < 2):
        packet["ready"] = False
        packet["cached_previous_analysis"] = True
        packet["message"] = (publication["reason"] if not publication["ready"] else
                             evidence["reason"] if not evidence["ready"] else
                             "Current contiguous history is unavailable: fewer than two timeframes ready")
    return packet


@app.route("/api/intelligence")
def api_intelligence():
    """Latest explanation-first Bitcoin analysis produced by scanner.py."""
    try:
        return jsonify(_history_annotated_packet(DATA_DIR / "latest_intelligence.json"))
    except FileNotFoundError:
        return jsonify({"ready": False, "message": "Start scanner.py and wait for one cycle"}), 200
    except (OSError, ValueError) as exc:
        return jsonify({"ready": False, "error": _public_error(exc)}), 200


@app.route("/api/radar")
def api_radar():
    try:
        return jsonify(_history_annotated_packet(DATA_DIR / "latest_radar.json"))
    except FileNotFoundError:
        return jsonify({"ready": False, "candidates": [],
                        "message": "Start the scanner and wait for one cycle"}), 200
    except (OSError, ValueError) as exc:
        return jsonify({"ready": False, "candidates": [], "error": _public_error(exc)}), 200


@app.route("/api/candle-matrix")
def api_candle_matrix():
    try:
        return jsonify(_history_annotated_packet(DATA_DIR / "latest_candle_matrix.json"))
    except FileNotFoundError:
        return jsonify({"ready": False, "frames": {},
                        "message": "Start the scanner and wait for one cycle"}), 200
    except (OSError, ValueError) as exc:
        return jsonify({"ready": False, "frames": {}, "error": _public_error(exc)}), 200


@app.route("/api/fib-fvg")
def api_fib_fvg():
    try:
        return jsonify(_history_annotated_packet(DATA_DIR / "latest_fib_fvg.json"))
    except FileNotFoundError:
        return jsonify({"ready": False, "timeframes": {},
                        "message": "Start the scanner and wait for one cycle"}), 200
    except (OSError, ValueError) as exc:
        return jsonify({"ready": False, "timeframes": {}, "error": _public_error(exc)}), 200


@app.route("/api/fib-fvg/events")
def api_fib_fvg_events():
    try:
        return jsonify(_history_annotated_packet(DATA_DIR / "latest_fib_fvg_events.json"))
    except (FileNotFoundError,OSError,ValueError) as exc:
        return jsonify({"ready":False,"events":[],"error":_public_error(exc)}),200


@app.route("/api/fib-fvg/research")
def api_fib_fvg_research():
    try:
        return jsonify(_history_annotated_packet(DATA_DIR / "latest_fib_fvg_research.json"))
    except (FileNotFoundError,OSError,ValueError) as exc:
        return jsonify({"ready":False,"timeframes":{},"error":_public_error(exc)}),200


@app.route("/api/smc-price-action")
def api_smc_price_action():
    try:
        return jsonify(_history_annotated_packet(DATA_DIR / "latest_smc_price_action.json"))
    except (FileNotFoundError,OSError,ValueError) as exc:
        return jsonify({"ready":False,"timeframes":{},"error":_public_error(exc)}),200


@app.route("/api/ma-rsi")
def api_ma_rsi():
    try:
        return jsonify(_history_annotated_packet(DATA_DIR / "latest_ma_rsi.json"))
    except (FileNotFoundError,OSError,ValueError) as exc:
        return jsonify({"ready":False,"timeframes":{},"error":_public_error(exc)}),200


@app.route("/api/terminal/candles")
def api_terminal_candles():
    """Return BTCUSD-only closed bars for the chart workstation."""
    timeframe=str(request.args.get("tf","M15")).upper()
    if timeframe not in TIMEFRAMES:
        return jsonify({
            "ready":False,"symbol":"BTCUSD","timeframe":timeframe,
            "candles":[],"error":"Unsupported BTCUSD timeframe",
        }),400
    try:
        limit=max(50,min(1000,int(request.args.get("limit",500))))
    except (TypeError,ValueError):
        limit=500
    snapshot, initial = _capture_publication()
    with terminal_lock:
        rows=list((terminal_cache["timeframes"].get(timeframe) or [])[-limit:])
        updated=terminal_cache.get("updated_utc")
        symbol=terminal_cache.get("symbol") or "BTCUSD"
        history_quality = copy.deepcopy(terminal_cache.get("history_quality", {}).get(timeframe))
    publication = _finish_publication(snapshot, initial)
    return jsonify({
        "ready":bool(rows) and publication["ready"],"publication_gate":publication,"cached_previous_analysis":bool(rows) and not publication["ready"],"symbol":symbol,"market":"BTCUSD only",
        "timeframe":timeframe,"closed_candles_only":True,
        "updated_utc":updated,"count":len(rows),"candles":rows,
        "history_quality":history_quality,
        "message":None if rows else "Start BTCUSD Super Agent and wait for one complete scan",
    })


@app.route("/api/export-ai-analysis", methods=["POST", "OPTIONS"])
def api_export_ai_analysis():
    if request.method == "OPTIONS":
        return jsonify({"ok": True})
    captured, initial = _capture_publication()
    history_waiting = bool(captured.get("history_quality")) and captured.get("timeframes_ready", 0) < 2
    if history_waiting or not initial["ready"]:
        return jsonify({"ok": False, "error": "Current history is unavailable; refusing to export an old analysis as current"}), 409
    try:
        snapshot = strict_json_read(DATA_DIR / "latest_ai_export_source.json")
        evidence = evidence_freshness(snapshot)
        if not evidence["ready"]:
            return jsonify({"ok":False,"error":"AI export snapshot unavailable: " + evidence["reason"]}),409
        if not _finish_publication(captured, initial)["ready"]:
            return jsonify({"ok":False,"error":"Publication became unavailable during export validation"}),409
        path=export_latest_to_desktop(snapshot=snapshot)
        return jsonify({"ok": True, "path": str(path), "filename": path.name})
    except ValueError as exc:
        return jsonify({"ok": False, "error": _public_error(exc)}), 422
    except OSError as exc:
        return jsonify({"ok": False, "error": _public_error(exc)}), 503

@app.route("/api/system/status")
def api_system_status():
    """Compact operational status for the research dashboard.

    This endpoint intentionally reports controls and data health only. It does
    not approve trades or imply that the strategy has a live edge.
    """
    with state_lock:
        snapshot = copy.deepcopy(state)
    try:
        last_scan = float(snapshot.get("last_scan_epoch") or 0)
    except (TypeError, ValueError):
        last_scan = 0.0
    if not math.isfinite(last_scan) or last_scan < 0:
        last_scan = 0.0
    age_seconds = round(max(0.0, time.time() - last_scan), 1) if last_scan else None
    try:
        scan_duration = float(snapshot.get("scan_duration_ms") or 0)
    except (TypeError, ValueError):
        scan_duration = math.nan
    if not math.isfinite(scan_duration) or scan_duration < 0:
        scan_duration = None
    try:
        timeframes_ready = int(snapshot.get("timeframes_ready") or 0)
    except (TypeError, ValueError, OverflowError):
        timeframes_ready = 0
    timeframes_ready = max(0, min(len(TIMEFRAMES), timeframes_ready))
    connected = bool(snapshot.get("connected"))
    publication = _publication_gate(snapshot)
    stale = not publication["ready"]
    age_seconds = publication["age_seconds"]
    error = snapshot.get("error") or ""
    if error:
        health = "degraded"
    elif not connected or stale:
        health = "waiting"
    else:
        health = "healthy"
    return jsonify({
        "version": APP_VERSION,
        "build": BUILD_LABEL,
        "config": _effective_config(),
        "swallowed_exceptions": dict(_SWALLOWED_EXCEPTIONS),
        "csp_reports": {"count": _CSP_REPORTS["count"], "last": list(_CSP_REPORTS["last"])},
        "mode": "RESEARCH / SHADOW",
        "execution_enabled": False,
        "health": health,
        "connected": connected,
        "stale": stale,
        "publication_gate": publication,
        "age_seconds": age_seconds,
        "scan_duration_ms": (
            round(scan_duration, 3) if scan_duration is not None else None
        ),
        "timeframes_ready": timeframes_ready,
        "history_quality": snapshot.get("history_quality", {}),
        "history_signal_gate": snapshot.get("history_signal_gate", {}),
        "signals_visible": len(_live_signal_rows(snapshot)),
        "protections": [
            "Closed-candle analysis",
            "Point-in-time multi-timeframe research",
            "Independent evidence-group voting",
            "Spread, geometry and minimum R:R gates",
            "Daily and portfolio risk limits",
            "News and regime safety gates",
            "Persistent audit and paper-trade ledger",
            "No automatic order execution",
        ],
        "disclaimer": "Research and paper-trading software; not financial advice.",
    })


# ── Backtest API ──────────────────────────────────────────────
@app.route("/api/backtest/status")
def api_bt_status():
    with bt_lock:
        status = {key:bt_state[key] for key in ("running","progress","step","message","error")}
        status["worker_busy"] = _web_workers.auxiliary_busy
        return jsonify(status)

@app.route("/api/backtest/results")
def api_bt_results():
    try:
        with bt_lock:
            generation = _bt_run_generation
            result_reference = bt_state.get("results")
            snapshot = copy.deepcopy(bt_state)
        if snapshot["running"]:
            return jsonify({"ready": False, "running": True,
                            "message": "Current backtest is still running"}), 202
        if snapshot.get("error") or snapshot.get("step") == "error":
            return jsonify({"ready": False, "error": snapshot.get("error") or
                            "Current backtest failed"}), 503
        if snapshot.get("results") is not None:
            result = strict_json_loads(json.dumps(snapshot["results"],
                default=str, allow_nan=False))
            source = "current_process"
        else:
            result = strict_json_read(RESULTS_FILE)
            source = "persisted_previous_run"
        if not isinstance(result, dict):
            raise ValueError("Backtest results must be a JSON object")
        # Older reports have no readiness flag; never upgrade an explicit denial
        # (or a truthy non-boolean value) to affirmative report readiness.
        if "ready" in result and result["ready"] is not True:
            raise ValueError("Backtest report is explicitly unavailable or has invalid readiness")
        validate_report_metrics(result)
        with bt_lock:
            if (generation != _bt_run_generation or bt_state.get("running") or
                    bt_state.get("error") != snapshot.get("error") or
                    bt_state.get("step") != snapshot.get("step") or
                    bt_state.get("results") is not result_reference):
                return jsonify({"ready": False,
                    "running": bool(bt_state.get("running")),
                    "error": "Backtest changed during result read; retry current status"}), 409
        result["result_source"] = source
        # Derived at the API boundary; never trust a persisted status claim.
        result["summary_consistency"] = event_report_consistency(result)
        # Round 77: provenance is surfaced as its own field — which
        # engine produced this file and which data it consumed. Files
        # from before the fingerprint existed report null rather than
        # an invented hash; non-event (legacy) files keep reporting
        # summary_consistency "not_checked" alongside it.
        _engine = result.get("engine") if isinstance(result.get("engine"), dict) else {}
        result["provenance"] = {
            "engine": _engine.get("name") or "unknown",
            "data_fingerprint": _engine.get("data_fingerprint"),
        }
        result["ready"] = True
        return jsonify(result)
    except FileNotFoundError:
        return jsonify({"error": "No results yet — click Run Backtest", "ready": False})
    except RecursionError:
        return jsonify({"error": "Backtest results exceed supported nesting", "ready": False}), 503
    except (OSError, ValueError, TypeError) as exc:
        return jsonify({"error": _public_error(exc), "ready": False}), 503

@app.route("/api/backtest/history")
def api_bt_history():
    """Round 93: bounded stored run summaries for two-run
    comparison. Corrupt history degrades to empty-with-note and
    never blocks the results view. Round 94: ?export=csv|json
    downloads the stored summaries."""
    try:
        limit = _bounded_limit_arg(50, 50)
        exports = request.args.getlist("export")
        if len(exports) > 1:
            raise ValueError("Duplicate export parameter")
        export = exports[0] if exports else ""
        if export not in ("", "csv", "json"):
            raise ValueError("Invalid export parameter")
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    from backtest_history import (HISTORY_FILENAME, format_history_csv,
                                  format_history_json, load_history)
    runs, note = load_history(BASE_DIR / HISTORY_FILENAME)
    if export == "csv":
        return Response(format_history_csv(runs[:limit]),
                        mimetype="text/csv",
                        headers={"Content-Disposition":
                                 "attachment; filename="
                                 "BTCUSD-backtest-run-history.csv"})
    if export == "json":
        return Response(format_history_json(runs[:limit], note),
                        mimetype="application/json",
                        headers={"Content-Disposition":
                                 "attachment; filename="
                                 "BTCUSD-backtest-run-history.json"})
    return jsonify(runs=runs[:limit], total_stored=len(runs), note=note,
                   model="Stored run summaries (allowlisted metrics and "
                         "provenance); research evidence, not "
                         "profitability proof.")


@app.route("/api/backtest/history/clear", methods=["POST"])
def api_bt_history_clear():
    """Round 94: clear stored run summaries. Behind the global
    mutation guard; explicit confirmation required in the body."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) - {"confirm"}:
        return jsonify(error="JSON object with confirm required"), 400
    if payload.get("confirm") is not True:
        return jsonify(error="Explicit confirmation required"), 400
    from backtest_history import HISTORY_FILENAME, clear_history
    try:
        cleared = clear_history(BASE_DIR / HISTORY_FILENAME)
    except OSError as exc:
        return jsonify(error="Run history unavailable: "
                       + _public_error(exc)), 503
    return jsonify(ok=True, cleared=cleared)


@app.route("/api/backtest/run", methods=["POST", "OPTIONS"])
def api_bt_run():
    global _bt_run_generation
    # OPTIONS is intercepted globally before this handler. Keep this guard for
    # direct invocation in tests or future framework changes.
    if request.method == "OPTIONS":
        return "", 204
    if _server_stop.is_set():
        return jsonify({"ready":False,"error":"Web server stopping or stopped"}),503
    if not MT5_AVAILABLE:
        return jsonify({
            "error": "MetaTrader5 not installed. Run: pip install MetaTrader5"
        }), 503
    with bt_lock:
        if bt_state["running"] or _web_workers.auxiliary_busy:
            return jsonify({
                "error": "Backtest already running or draining",
                "progress": bt_state["progress"],
            }), 409
        _bt_run_generation += 1
        bt_state["running"]  = True
        bt_state["progress"] = 0
        bt_state["step"]     = "starting"
        bt_state["message"]  = "Starting backtest..."
        bt_state["error"]    = ""
        bt_state["results"]  = None

    def _run():
        try:
            _bt_update(5, "loading", "Connecting to MT5...")
            feed = MT5Feed("BTCUSD")
            feed_error = None
            try:
                if not feed.connect():
                    _bt_error("Cannot connect to MT5. Make sure MT5 is open and logged in.")
                    return
                research_identity = capture_feed_identity(feed)
                tfs   = ["M5", "M15", "H1"]
                dfs   = {}
                skipped_tfs = {}
                for idx, tf in enumerate(tfs):
                    _bt_update(10 + idx*8, "loading", f"Loading {tf} history (400 bars)...")
                    df = feed.get_ohlcv(tf, bars=400)
                    require_feed_identity(feed, research_identity)
                    if df is not None and len(df) >= 151:
                        dfs[tf] = df
                    else:
                        skipped_tfs[tf] = "Insufficient history: at least 151 bars required for 150-bar warmup and a next-bar entry"
                        _bt_update(None, None, f"WARNING: {tf} insufficient data, skipping")
                if dfs:
                    quote = feed.get_tick()
                    require_feed_identity(feed, research_identity)
                    quote_gate = validate_live_quote(quote)
                    if not quote_gate["accepted"]:
                        _bt_error("Backtest spread quote unavailable: " + quote_gate["reason"])
                        return
                    observed_spread = float(quote["ask"])-float(quote["bid"])
                    spread_quote_time = quote["time"].astimezone(timezone.utc).isoformat()
            except BaseException as primary:
                feed_error = primary
                raise
            finally:
                try:
                    feed.disconnect()
                except BaseException as cleanup:
                    if feed_error is None:
                        raise
                    try:
                        feed_error.add_note("Backtest feed disconnect cleanup failed: " + type(cleanup).__name__)
                    except BaseException:
                        pass

            if not dfs:
                _bt_error("No data loaded. Check MT5 connection and symbol.")
                return

            from backtest import detect_regime
            from detectors import run_detectors
            from event_backtester import (
                BacktestConfig,
                EventBacktester,
                block_bootstrap_equity,
                summarize,
            )
            all_trades = []
            rejection_counts = {}

            for i, (tf, df) in enumerate(dfs.items()):
                base_pct = 35 + i * 20
                _bt_update(base_pct, "scanning", f"Scanning {tf} — {len(df)} bars...")
                cfg = BacktestConfig(
                    warmup_bars=150,
                    max_hold_bars=30,
                    min_confidence=68.0,
                    spread=observed_spread,
                    slippage=0.0,
                    level_policy="preserve",
                    bar_price_basis="bid",
                )
                bt = EventBacktester(cfg)
                trd = bt.run(
                    df,
                    lambda history, timeframe=tf: run_detectors(
                        history, timeframe, include_experimental=False
                    ),
                )
                all_trades.extend(trd)
                rejection_counts[tf] = dict(bt.rejections)
                _bt_update(base_pct + 18, "scanning", f"{tf} done — {len(trd)} trades found")

            _bt_update(82, "analyzing", f"Analyzing {len(all_trades)} trades...")
            results = summarize(all_trades)
            if not all_trades:
                results["sample_message"] = "No completed trades in the eligible history under the unchanged configured rules; no performance evidence"

            from backtest import data_fingerprint
            results["engine"] = {
                "name": "chronological_event_backtester",
                "data_fingerprint": data_fingerprint(dfs),
                "next_bar_entry": True,
                "signal_levels_preserved": True,
                "same_bar_policy": "stop_first",
                "spread_model": "fresh worker bid/ask spread sampled once as a constant historical proxy",
                "spread_quote_time_utc": spread_quote_time,
                "spread_quote_symbol": feed.symbol,
                "bar_price_basis": "bid (MT5 chart bars)",
                "spread_price_units": observed_spread,
                "slippage_price_units": 0.0,
                "commission_per_lot_per_side": 0.0,
                "rejections": rejection_counts,
                "history_coverage": {
                    "requested_timeframes": tfs,
                    "requested_bars_per_timeframe": 400,
                    "warmup_bars": 150,
                    "loaded_timeframes": {tf:{"bars":len(df),
                        "first_bar_utc":df.index[0].tz_convert("UTC").isoformat(),
                        "last_bar_utc":df.index[-1].tz_convert("UTC").isoformat()} for tf,df in dfs.items()},
                    "skipped_timeframes": skipped_tfs,
                    "complete": not skipped_tfs,
                },
                "limitations": [
                    "Historical spread was unavailable in MT5 OHLC and is proxied",
                    "No queue position, latency, market impact, or funding cash flow",
                    "Results are research evidence, not a profitability claim",
                ],
            }

            # Regime
            _bt_update(88, "analyzing", "Detecting market regimes...")
            try:
                for tf, df in dfs.items():
                    results.setdefault("regime", {})[tf] = detect_regime(df)
                    r = results["regime"][tf]
                    results.setdefault("regime_recommendations", {})[tf] = {
                        "best":  r.get("best_strategies", []),
                        "avoid": r.get("avoid_strategies", []),
                        "confidence_adj": r.get("confidence_adj", 0),
                        "regime": r.get("regime", "NEUTRAL"),
                        "description": r.get("description", ""),
                    }
            except Exception as exc:
                results["regime_error"] = (
                    f"{type(exc).__name__}: {str(exc)[:200]}"
                )

            # Moving-block bootstrap preserves observed streak dependence.
            _bt_update(93, "analyzing", "Running block-bootstrap simulation...")
            try:
                mc = block_bootstrap_equity(
                    all_trades, n_trades=100, n_simulations=500,
                    initial_balance=10000, risk_pct=1.0,
                )
                if mc:
                    mc["win_rate_used"] = str(results["win_rate"]) + "%"
                    results["monte_carlo"] = mc
            except Exception as e:
                results["monte_carlo_error"] = str(e)

            # Do not start a new result publication after a remembered stop.
            if _server_stop.is_set():
                _bt_error("Backtest publication cancelled by server shutdown")
                return
            atomic_json_write(RESULTS_FILE, results)
            try:
                # Round 93: bounded run history for comparison. A
                # history fault must never block result publication.
                from backtest_history import HISTORY_FILENAME, record_run
                record_run(BASE_DIR / HISTORY_FILENAME, results)
            except Exception as exc:
                log.warning("Backtest run history not recorded: %s",
                            type(exc).__name__)

            with bt_lock:
                bt_state["results"]  = results
                bt_state["running"]  = False
                bt_state["progress"] = 100
                bt_state["step"]     = "done"
                bt_state["message"]  = f"Complete — {len(all_trades)} trades analyzed · Win rate: {results['win_rate']}%"

        except BaseException as e:
            _bt_error("Backtest error: " + error_text(e))
            if not isinstance(e, Exception):
                raise  # Preserve fatal/interruption diagnosis for the worker owner.

    # Keep admission reserved through startup acknowledgement and its error
    # publication. Synchronous start-failure callbacks reenter this RLock;
    # real worker updates wait until the starter has completed this boundary.
    with bt_lock:
        try:
            _web_workers.start_auxiliary(_run)
        except BaseException as exc:
            message = "Cannot start backtest worker: " + error_text(exc)
            _bt_error(message)
            if not isinstance(exc, Exception):
                raise
            return jsonify({"ready": False, "error": message}), 503
    return jsonify({"status": "started", "message": "Backtest running..."})


def _bt_update(progress, step, message):
    with bt_lock:
        if progress is not None:
            bt_state["progress"] = progress
        if step is not None:
            bt_state["step"] = step
        bt_state["message"] = message

def _bt_error(msg):
    with bt_lock:
        bt_state["running"]  = False
        bt_state["step"]     = "error"
        bt_state["error"]    = msg
        bt_state["message"]  = "Error: " + msg[:80]


# ── Confluence API ────────────────────────────────────────────
@app.route("/api/confluence")
def api_confluence():
    snapshot, initial = _capture_publication()
    sigs = _live_signal_rows(snapshot)
    if not sigs:
        publication = _finish_publication(snapshot, initial)
        return jsonify({
            "ready": publication["ready"], "publication_gate": publication,
            "buy":  {"score":0,"max_score":10,"grade":"F","action":"No live signals yet","reasons":[]},
            "sell": {"score":0,"max_score":10,"grade":"F","action":"No live signals yet","reasons":[]},
        })
    try:
        from backtest import confluence_score
        from patterns import Direction, PatternType
        from dataclasses import dataclass, field
        from datetime import datetime as dt

        @dataclass
        class FP:
            name:str; ptype:object; direction:object; confidence:float
            timeframe:str; timestamp:object; entry:float
            stop_loss:float; take_profit:float
            notes:str=""; key_levels:list=field(default_factory=list)

        patterns = []
        skipped = []
        for s in sigs:
            try:
                d  = Direction.BULLISH if s["direction"]=="BULLISH" else Direction.BEARISH if s["direction"]=="BEARISH" else Direction.NEUTRAL
                pt = PatternType(s["type"]) if s["type"] in [e.value for e in PatternType] else PatternType.CHART
                patterns.append(FP(name=s["name"],ptype=pt,direction=d,confidence=s["confidence"],
                                   timeframe=s["timeframe"],timestamp=dt.now(),
                                   entry=s["entry"],stop_loss=s["sl"],take_profit=s["tp"],notes=s["notes"]))
            except (KeyError, TypeError, ValueError) as exc:
                skipped.append(
                    f"{type(exc).__name__}: {str(exc)[:120]}"
                )

        scores = {"buy": confluence_score(patterns,"BUY"),
                  "sell": confluence_score(patterns,"SELL")}
        publication = _finish_publication(snapshot, initial)
        if publication["ready"] and len(_live_signal_rows(snapshot)) != len(sigs):
            publication = {**publication, "ready": False,
                           "reason": "Live signals expired during confluence scoring"}
        if not publication["ready"]:
            scores = {side: {"score":0,"max_score":10,"grade":"F",
                            "action":"Current confluence unavailable","reasons":[]}
                      for side in ("buy", "sell")}
        expiry = min(datetime.fromisoformat(row["expires_utc"]) for row in sigs).isoformat()
        return jsonify({**scores, "expires_utc":expiry, "ready":publication["ready"],
                        "publication_gate":publication,
                        "skipped_malformed_signals":len(skipped)})
    except Exception as e:
        return jsonify({"ready":False,"error":_public_error(e)}),503


# ── Regime API ────────────────────────────────────────────────
@app.route("/api/regime")
def api_regime():
    snapshot, publication = _capture_publication()
    if not publication["ready"]:
        return jsonify({"ready":False,"publication_gate":publication,"error":"No current completed analysis"})
    with terminal_lock:
        candles = copy.deepcopy(terminal_cache.get("timeframes", {}))
    if not candles:
        return jsonify({"ready":False,"error":"No full-history chart cache yet"})
    try:
        from backtest import detect_regime
        import pandas as pd
        regimes = {}
        for tf, cdata in candles.items():
            if not cdata or len(cdata)<200:
                continue
            instants=[]
            for row in cdata:
                stamp=pd.Timestamp(row["t"])
                if pd.isna(stamp) or stamp.tzinfo is None or stamp.utcoffset() is None:
                    raise ValueError("Regime candle times must be timezone-aware")
                instants.append(stamp.tz_convert("UTC"))
            df=pd.DataFrame(cdata,index=pd.DatetimeIndex(instants))
            df=df.rename(columns={"o":"Open","h":"High","l":"Low","c":"Close","v":"Volume"})
            regimes[tf]=detect_regime(df)
        publication = _finish_publication(snapshot, publication)
        if not publication["ready"]:
            return jsonify({"ready":False,"publication_gate":publication,
                            "error":"Publication changed or became unavailable during regime calculation"})
        return jsonify({**regimes,"ready":bool(regimes),"publication_gate":publication})
    except (ValueError,TypeError,KeyError) as exc:
        return jsonify({"ready":False,"error":_public_error(exc)}),503



# ── Confluence categories ─────────────────────────────────────
_CONF_CATS = {
    "strategy":      lambda s: any(k in s["name"] for k in ["Resistance-Flip","Support-Flip","Consolidation Breakout","EMA Trend Pullback","Stop-Hunt Reversal"]),
    "trend_ema":     lambda s: any(k in s["name"] for k in ["EMA Stack","EMA Bullish","EMA Bearish","EMA 8/21","Price Above EMA","Price Below EMA"]),
    "momentum":      lambda s: any(k in s["name"] for k in ["RSI","MACD","Stoch","CCI","ADX","Parabolic"]),
    "structure":     lambda s: any(k in s["name"] for k in ["CHoCH","BOS","Market Structure","Bullish Market","Bearish Market"]),
    "candle":        lambda s: s.get("type") == "CANDLE",
    "sr_level":      lambda s: s.get("type") == "SR" or "Round Number" in s["name"],
    "volume":        lambda s: any(k in s["name"] for k in ["OBV","VWAP","Volume Spike","MFI"]),
    "session":       lambda s: s.get("type") == "SESSION" and not any(k in s["name"] for k in ["Dead","Avoid","Asian"]),
    "ote_fvg_ob":    lambda s: any(k in s["name"] for k in ["OTE Zone","Order Block","FVG","Fair Value"]),
    "bill_williams": lambda s: any(k in s["name"] for k in ["Alligator EATING","AO Zero Line"]),
    "killzone":      lambda s: s.get("type") in ("KILLZONE",) or "Killzone" in s["name"] or "KZ" in s["name"],
    "fibonacci":     lambda s: s.get("type") == "FIBONACCI" or "Fib" in s["name"] or "Fibonacci" in s["name"],
    "htf_bias":      lambda s: s.get("type") == "HTF_BIAS" or "HTF Bias" in s["name"],
    "probability":   lambda s: s.get("type") == "PROBABILITY" or "Win Probability" in s["name"],
}

def _score_conf(signals, direction):
    dir_key = "BULLISH" if direction == "BUY" else "BEARISH"
    matched = [s for s in signals if s["direction"] == dir_key and float(s.get("rr",0)) >= 1.5]
    hit = {}; cats = []
    for cat, fn in _CONF_CATS.items():
        for s in matched:
            if cat not in hit:
                try:
                    if fn(s): hit[cat]=True; cats.append(cat); break
                except Exception: _note_swallowed("confluence_category")
    return len(hit), cats

def _save_best_setups_to_db(all_signals):
    if not DB_AVAILABLE: return
    for tf in ["M1","M5","M15","H1"]:
        tfs = [s for s in all_signals if s["timeframe"] == tf]
        if not tfs: continue
        bull_c = sum(s["confidence"] for s in tfs if s["direction"]=="BULLISH")
        bear_c = sum(s["confidence"] for s in tfs if s["direction"]=="BEARISH")
        total  = bull_c + bear_c
        if not total: continue
        bp = bull_c / total
        if bp > 0.57: direction, dir_key = "BUY", "BULLISH"
        elif bp < 0.43: direction, dir_key = "SELL", "BEARISH"
        else: continue
        score, cats = _score_conf(tfs, direction)
        if score < 3: continue
        candidates = sorted(
            [s for s in tfs if s["direction"]==dir_key and float(s.get("rr",0))>=1.5],
            key=lambda x: x["confidence"], reverse=True
        )
        if not candidates: continue
        lead = next((s for s in candidates if any(k in s["name"] for k in
            ["Resistance-Flip","Support-Flip","Consolidation Breakout","EMA Trend Pullback","Stop-Hunt Reversal"]
        )), candidates[0])
        grade = "A" if score>=6 and lead["confidence"]>=82 else "B" if score>=4 and lead["confidence"]>=75 else "C"
        sess = next((s["name"] for s in all_signals if s.get("type")=="SESSION"), "")
        if setup_already_fired(lead["name"], direction, tf, float(lead["entry"]), 900): continue
        try:
            row_id = save_setup({
                "name": lead["name"], "pattern_type": lead.get("type",""),
                "direction": direction, "timeframe": tf,
                "entry": float(lead["entry"]), "sl": float(lead["sl"]),
                "tp": float(lead["tp"]), "rr": float(lead.get("rr",0)),
                "confidence": float(lead["confidence"]), "grade": grade,
                "confluence_score": score, "confluence_cats": cats,
                "session_name": sess[:60], "notes": lead.get("notes","")[:200],
            })
            log.info(f"[DB] Setup #{row_id}: {direction} {lead['name']} [{tf}] Grade {grade}")
        except Exception as e:
            log.info(f"[DB] Save error: {e}")



@app.route("/api/position-size")
def api_position_size():
    """Advisory BTC CFD size using broker tick size/value inputs."""
    try:
        balance=float(request.args.get("balance",0)); risk_pct=float(request.args.get("risk_pct",1.0))
        entry=float(request.args.get("entry",0)); sl=float(request.args.get("sl",0))
        tick_size=float(request.args.get("tick_size",0)); tick_value=float(request.args.get("tick_value",0))
        volume_min=float(request.args.get("volume_min",0.01)); volume_max=float(request.args.get("volume_max",100.0))
        volume_step=float(request.args.get("volume_step",0.01))
        result, status = calculate_position_size(
            balance, risk_pct, entry, sl, tick_size, tick_value,
            volume_min, volume_max, volume_step,
        )
        return jsonify(result), status
    except (TypeError, ValueError) as exc:
        return jsonify({"error":f"Invalid numeric input: {exc}"}), 400

# ── Database API endpoints ────────────────────────────────────
def _db_read_response(reader):
    try:
        value=strict_json_loads(json.dumps(reader(),default=str,allow_nan=False))
        return jsonify(value)
    except Exception as exc:
        return jsonify({'ready':False,'error':'Database read unavailable: '+error_text(exc)}),503


@app.route("/api/db/stats")
def api_db_stats():
    if not DB_AVAILABLE:return jsonify({'ready':False,'error':'DB not available'}),503
    return _db_read_response(get_db_stats)


@app.route("/api/db/backtest")
def api_db_backtest():
    if not DB_AVAILABLE:return jsonify({'ready':False,'error':'DB not available'}),503
    return _db_read_response(get_backtest_analytics)

@app.route("/api/db/export", methods=["POST"])
def api_db_export():
    if not DB_AVAILABLE:
        return jsonify({"error": "DB not available"}), 503
    try:
        result = export_to_json()
        return jsonify({"ok": True, "exported": result})
    except Exception as e:
        return jsonify({"error": _public_error(e)}), 500

@app.route("/api/db/clear", methods=["POST"])
def api_db_clear():
    if not DB_AVAILABLE:
        return jsonify({"error": "DB not available"}), 503
    payload = request.get_json(silent=True)
    if not isinstance(payload,dict):
        return jsonify({"error":"JSON object required"}),400
    if payload.get("confirm") != "DELETE BTCUSD RESEARCH DATA":
        return jsonify({"error": "Explicit deletion confirmation required"}), 400
    try:
        from database import backup_and_clear
        return jsonify(backup_and_clear())
    except Exception as e:
        return jsonify({"error": _public_error(e)}), 500

@app.route("/api/db/signals")
def api_db_signals():
    role={'evidence_role':'historical_recorded_detector_signals','live_entry_approval':False}
    if not DB_AVAILABLE:return jsonify({**role,'ready':False,'error':'DB not available','signals':[]}),503
    try:
        import re
        for name in ('limit','tf'):
            if len(request.args.getlist(name))>1:raise ValueError('Duplicate signal query parameter: '+name)
        raw=request.args.get('limit','200')
        if not re.fullmatch(r'[1-9][0-9]{0,3}',raw):raise ValueError('Signal limit must be canonical decimal from 1 to 1000')
        limit=int(raw)
        if not 1<=limit<=1000:raise ValueError('Signal limit must be from 1 to 1000')
        tf=request.args.get('tf','').strip().upper()
        if tf and tf not in TIMEFRAMES:raise ValueError('Unsupported BTCUSD timeframe')
    except ValueError as exc:
        return jsonify({**role,'ready':False,'error':str(exc),'signals':[]}),400
    try:
        from database import get_recent_signals,SignalEvidenceError
        signals=get_recent_signals(limit,tf)
        return jsonify({**role,'ready':True,'signals':signals,'returned':len(signals),'limit':limit,'timeframe':tf})
    except SignalEvidenceError as exc:
        return jsonify({**role,'ready':False,'error':str(exc),'signals':[],
            'invalid_signal_records':exc.invalid_count,'invalid_signal_ids':exc.invalid_ids}),503
    except Exception as exc:
        return jsonify({**role,'ready':False,'error':'Signal read unavailable: '+error_text(exc),'signals':[]}),503

# ── Scanner loop ──────────────────────────────────────────────
#
# Data-first architecture:
#   Step 1  — Fetch ALL chart data for every timeframe (500 bars each)
#   Step 2  — Validate completeness before doing any analysis
#   Step 3  — Run patterns on the complete dataset
#   Step 4  — Publish results to state
#
# This ensures every indicator (EMA200, ATR, RSI, swing detection) has
# enough bars to warm up properly before a single pattern fires.
#
BARS_TO_FETCH   = 500   # enough for EMA200 + full pattern context
BARS_FOR_CHART  = 120   # candles sent to the browser chart

def scanner_loop(stop_event=None):
    event = _server_stop if stop_event is None else stop_event
    if event.is_set():
        return
    if not MT5_AVAILABLE:
        _block_live_publication("MetaTrader5 not installed. Run: pip install MetaTrader5")
        return
    feed = MT5Feed("BTCUSD")
    exit_reason = "Scanner worker stopped"
    try:
        if not _connect_web_feed(feed, event):
            return
        with state_lock:
            state["error"] = ""
            state["diag"] = {"mt5_connected": False, "retry_count": 0}
        log.info("[Scanner] MT5 terminal lease acquired; waiting for broker connection and fresh quotes.")

        scan_errors = 0
        fib_research_report = {}
        history_signature = None
        history_fingerprints = {}
        previous_history_notice = None
        terminal_signatures = {}
        web_router = RegimeRouter()
        web_news_gate = NewsGate.from_csv(
            DATA_DIR / "news_calendar.csv",
            minutes_before=30, minutes_after=30,
        )

        while not event.is_set():
            try:
                cycle_started = time.perf_counter()
                # ── STEP 1: Get live tick first ──────────────────────────
                tick = feed.get_tick()
                quote = validate_live_quote(tick)
                if not quote["accepted"]:
                    scan_errors = _web_feed_failure(feed, quote["reason"], scan_errors,event)
                    _wait_for_stop(3,event)
                    continue
                cycle_identity = capture_feed_identity(feed)
                tick_time = tick["time"]
                with state_lock:
                    state["publication_state"] = "BUILDING"
                    state["connected"] = True
                    state["transport_connected"] = True
                    state["signals"] = []
                cur     = tick.get("mid", tick["bid"] + (tick["ask"]-tick["bid"])/2)
                # ── STEP 2: Fetch full chart data for ALL timeframes ─────
                # Do this BEFORE any analysis so we have complete datasets
                chart_data, history_quality = collect_live_histories(
                    feed, TIMEFRAMES, bars=BARS_TO_FETCH
                )
                fetch_done = time.perf_counter()
                fetch_ok = len(chart_data)
                history_gate = history_signal_gate(history_quality)
                history_warning = history_gate["reason"] if history_gate["blocked"] else ""
                notice = tuple((tf, row["status"], row.get("usable_rows"), row["reason"])
                               for tf, row in history_quality.items())
                if notice != previous_history_notice:
                    for tf, row in history_quality.items():
                        if row["status"] != "READY":
                            log.info(f"[History] {tf}: {row['status']} — {row['reason']}")
                            for gap in row.get("gap_locations", [])[-1:]:
                                log.info(f"[History] {tf}: gap {gap['before']} -> {gap['after']} "
                                      f"({gap['missing_intervals']} missing intervals)")
                    previous_history_notice = notice
                # Remove stale signals and unavailable chart frames before any
                # early return. History faults are not terminal transport faults.
                with state_lock:
                    state["history_quality"] = history_quality
                    state["history_signal_gate"] = history_gate
                    state["diag"]["history_quality"] = history_quality
                    state["diag"]["history_signal_gate"] = history_gate
                    state["timeframes_ready"] = fetch_ok
                    state["connected"] = True
                    if history_gate["blocked"]:
                        state["signals"] = []
                    state["candles"] = {tf: rows for tf, rows in state["candles"].items()
                                        if tf in chart_data}
                    state["error"] = history_warning
                with terminal_lock:
                    terminal_cache["timeframes"] = {
                        tf: rows for tf, rows in terminal_cache["timeframes"].items() if tf in chart_data}
                    terminal_cache["history_quality"] = history_quality
                    terminal_signatures = {tf: sig for tf, sig in terminal_signatures.items()
                                           if tf in chart_data}
                signature = (cycle_identity,
                             tuple((tf, (history_quality[tf].get("gap_locations") or [{}])[-1].get("after"))
                                   for tf in chart_data))
                fingerprints = {tf:(str(df.index[-1]),frame_fingerprint(df)) for tf,df in chart_data.items()}
                revised = any(tf in history_fingerprints and history_fingerprints[tf][0]==row[0]
                              and history_fingerprints[tf][1]!=row[1] for tf,row in fingerprints.items())
                history_fingerprints = fingerprints
                if signature != history_signature or revised:
                    fib_research_report = {}  # Never carry research from a removed/pre-gap segment.
                    history_signature = signature
                if fetch_ok < 2:
                    with state_lock:
                        state["publication_state"] = "BLOCKED"
                        state["error"] = (f"Waiting for contiguous closed history: "
                                          f"{fetch_ok}/{len(TIMEFRAMES)} timeframes ready; "
                                          "check history_quality diagnostics")
                        for key in ("radar", "candle_matrix", "fib_fvg", "fib_fvg_events",
                                    "fib_fvg_research", "smc_price_action", "ma_rsi", "mtf_confluence"):
                            state[key] = {"ready": False, "reason": state["error"]}
                    scan_errors = 0  # No reconnect storm for reproducible candle faults.
                    _wait_for_stop(5,event)
                    continue

                require_feed_identity(feed, cycle_identity)

                # Dashboard change is anchored to the previous completed daily
                # close, not to the prior 8-second scanner tick.
                d1 = chart_data.get("D1")
                day_reference, change, chg_pct = daily_price_change(cur, d1)

                # ── STEP 3: Build chart candles for the browser ──────────
                # Send the most recent BARS_FOR_CHART bars to the frontend
                candles_data = {}
                for tf, df in chart_data.items():
                    recent = df.tail(BARS_FOR_CHART)
                    candles_data[tf] = [
                        {"t": str(r.Index),
                         "o": float(r.Open),
                         "h": float(r.High),
                         "l": float(r.Low),
                         "c": float(r.Close),
                         "v": float(r.Volume)}
                        for r in recent.itertuples()
                    ]

                # Update the deep chart cache only when a timeframe receives a new
                # closed candle.  Tick-only cycles therefore avoid rebuilding and
                # serializing 4,000 chart rows.
                terminal_updates={}
                for tf,df in chart_data.items():
                    last=df.iloc[-1]
                    signature=(
                        cycle_identity, fingerprints[tf][1],str(df.index[0]),str(df.index[-1]),len(df),
                        float(last["Open"]),float(last["High"]),float(last["Low"]),
                        float(last["Close"]),float(last["Volume"]),
                    )
                    if terminal_signatures.get(tf)==signature:
                        continue
                    terminal_signatures[tf]=signature
                    terminal_updates[tf]=[
                        {
                            "t":str(row.Index),
                            "o":float(row.Open),
                            "h":float(row.High),
                            "l":float(row.Low),
                            "c":float(row.Close),
                            "v":float(row.Volume),
                        }
                        for row in df.tail(1000).itertuples()
                    ]
                if terminal_updates:
                    with terminal_lock:
                        terminal_cache["symbol"]=getattr(feed,"symbol","BTCUSD")
                        terminal_cache["updated_utc"]=datetime.now(timezone.utc).isoformat()
                        terminal_cache["timeframes"].update(terminal_updates)

                # ── STEP 4: Run pattern analysis on full datasets ─────────
                # Now that we have complete data, apply all pattern logic
                all_signals = []
                signal_patterns = {}
                candle_matrix = build_candle_matrix(chart_data, TIMEFRAMES)
                save_candle_matrix(candle_matrix)
                fib_fvg = build_fib_fvg_analysis(chart_data)
                save_fib_fvg(fib_fvg)
                smc_price_action=build_smc_price_action(chart_data)
                save_smc_price_action(smc_price_action)
                ma_rsi=build_ma_rsi_analysis(chart_data)
                save_ma_rsi(ma_rsi)
                tracker_snapshot=update_zone_tracker(fib_fvg)
                if not fib_research_report or state.get("scan_count",0)%60==0:
                    fib_research_report=build_fib_fvg_research(chart_data)
                    save_fib_fvg_research(fib_research_report)
                radar = scan_trade_radar(
                    chart_data, candle_matrix, fib_fvg=fib_fvg,
                    smc_price_action=smc_price_action,ma_rsi=ma_rsi
                )
                save_radar(radar)
                analysis_done = time.perf_counter()

                # One Engine (Round 76): the detector pass + partition are
                # shared with the standalone scanner via scan_cycle.
                from scan_cycle import scan_timeframes
                raw_scan_results = scan_timeframes(
                    chart_data, detectors=(scan_all, detect_playbooks),
                    strict=True, error_text=error_text)

                from signal_filter import SignalFilter, compute_mtf_confluence
                raw_scan_results, setup_watchlist = partition_entry_candidates(
                    raw_scan_results
                )
                decision_now = datetime.now(timezone.utc)
                decision_tick_age = (decision_now - tick_time).total_seconds()
                from health_monitor import DEFAULT_MAX_TICK_AGE_SECONDS
                if decision_tick_age > DEFAULT_MAX_TICK_AGE_SECONDS:
                    _block_live_publication("Quote expired during analysis")
                    _wait_for_stop(3,event)
                    continue
                web_filter = SignalFilter(
                    min_confidence=72, min_grade="B", max_per_tf_per_side=2
                )
                filtered_scan_results, web_htf_bias, web_regime, _, _ = (
                    web_filter.process(
                        raw_scan_results,
                        {"H1": chart_data.get("H1"), "H4": chart_data.get("H4")},
                        as_of=decision_now,
                        apply_dedup=False,
                    )
                )
                filtered_scan_results, web_route_reasons = (
                    web_router.filter_results(
                        filtered_scan_results, web_regime
                    )
                )
                filtered_scan_results, lifecycle_watchlist = partition_live_signals(
                    filtered_scan_results,
                    bid=float(tick.get("bid") or cur),
                    ask=float(tick.get("ask") or cur),
                    as_of=decision_now,
                )
                filtered_scan_results, web_candle_blocks = filter_signal_map(
                    candle_matrix, filtered_scan_results
                )
                if history_gate["blocked"]:
                    filtered_scan_results = {tf: [] for tf in filtered_scan_results}
                web_vote = vote(filtered_scan_results, min_groups=2)
                web_news = web_news_gate.evaluate(decision_now)
                web_confluence = compute_mtf_confluence(
                    filtered_scan_results, web_htf_bias
                )

                for _tf, patterns in filtered_scan_results.items():
                    for p in patterns:
                        if p.confidence >= 68:
                            if web_vote.side != p.signal or web_news.blocked:
                                continue
                            # Split context header from original trading notes
                            raw_notes = p.notes
                            ctx_hdr   = ""
                            if "|| " in raw_notes:
                                parts     = raw_notes.split("|| ", 1)
                                ctx_hdr   = parts[0]
                                raw_notes = parts[1]
                            signal = {
                                "name":       p.name,
                                "type":       p.ptype.value,
                                "signal":     p.signal,
                                "direction":  p.direction.value,
                                "confidence": round(p.confidence, 1),
                                "score_semantics": getattr(
                                    p, "_score_semantics",
                                    "ranking_score_not_probability",
                                ),
                                "score_components": getattr(
                                    p, "_score_components", {}
                                ),
                                "grade": getattr(p, "_grade", "?"),
                                "timeframe":  p.timeframe,
                                "entry":      float(p.entry),
                                "sl":         float(p.stop_loss),
                                "tp":         float(p.take_profit),
                                "rr":         p.rr,
                                "notes":      raw_notes,
                                "context":    ctx_hdr,
                                "timestamp":  p.timestamp.strftime("%H:%M:%S"),
                                "signal_time": p.timestamp.isoformat(),
                                "event_id": (
                                    f"{p.timeframe}:{p.direction.value}:"
                                    f"{p.name}:{p.timestamp.isoformat()}"
                                ),
                                "key_levels": getattr(p, "key_levels", []),
                                "setup_atr": getattr(p, "setup_atr", None),
                                "entry_mode": getattr(
                                    p, "entry_mode", "MARKET_NEXT_OPEN"
                                ),
                            }
                            lifecycle = getattr(p, "_lifecycle", {})
                            signal["lifecycle_status"] = lifecycle.get(
                                "status", "ACTIONABLE"
                            )
                            signal["lifecycle_reason"] = lifecycle.get("reason", "")
                            signal["age_seconds"] = lifecycle.get("age_seconds", 0)
                            signal["live_rr"] = lifecycle.get("live_rr")
                            signal["expires_utc"] = (p.timestamp + timedelta(seconds=TIMEFRAME_SECONDS[p.timeframe]
                                + lifecycle["entry_window_seconds"])).isoformat()
                            signal["market_price"] = float(p.entry)
                            signal["setup_entry"] = lifecycle.get(
                                "setup_entry", getattr(p, "_setup_entry", p.entry)
                            )
                            signal["entry_gap_r"] = lifecycle.get("gap_r")
                            all_signals.append(signal)
                            signal_patterns[signal["event_id"]] = p

                account = feed.get_account()
                require_feed_identity(feed, cycle_identity)
                final_time = datetime.now(timezone.utc)
                final_quote = validate_live_quote(tick, as_of=final_time)
                if not final_quote["accepted"]:
                    _block_live_publication("Quote expired before publication")
                    _wait_for_stop(3,event)
                    continue
                from signal_lifecycle import qualify_live_pattern
                final_blocks = []
                accepted_signals = []
                for signal in all_signals:
                    live, decision = qualify_live_pattern(signal_patterns[signal["event_id"]],
                        bid=tick["bid"], ask=tick["ask"], as_of=final_time)
                    if live is not None:
                        accepted_signals.append(signal)
                    else:
                        final_blocks.append({"event_id":signal["event_id"], **decision})
                final_filtered, _ = partition_live_signals(filtered_scan_results,
                    bid=tick["bid"],ask=tick["ask"],as_of=final_time)
                final_vote = vote(final_filtered,min_groups=2)
                accepted_signals = [signal for signal in accepted_signals if signal["signal"]==final_vote.side]
                if web_news_gate.evaluate(final_time).blocked:
                    accepted_signals = []
                all_signals = accepted_signals
                all_signals.sort(key=lambda x: x["confidence"], reverse=True)
                # Round 77: export parity with the standalone scanner —
                # it embeds its real filtered results and intelligence
                # packet; the server exported two empty dicts, and never
                # built intelligence at all (its latest_intelligence.json
                # only existed if a scanner also ran). The public/btc/
                # options contexts stay None here: the server loop has
                # no in-cycle source for them.
                from market_intelligence import build_intelligence, save_intelligence
                intelligence = build_intelligence(
                    tick=tick, df_map=chart_data, filtered=filtered_scan_results,
                    public_snapshot=None)
                save_intelligence(intelligence)
                export_snapshot=build_export_snapshot(
                    symbol=getattr(feed,"symbol","BTCUSD"),df_map=chart_data,
                    filtered=final_filtered,intelligence=intelligence,radar=radar,
                    candle_matrix=candle_matrix,fib_fvg=fib_fvg,
                    fib_fvg_tracker=tracker_snapshot,
                    fib_fvg_research=fib_research_report,
                    smc_price_action=smc_price_action,
                    ma_rsi=ma_rsi,
                )
                export_snapshot["history_quality"] = history_quality
                export_snapshot["history_signal_gate"] = history_gate
                export_snapshot["signals"]=all_signals
                if event.is_set():
                    break
                save_export_snapshot(export_snapshot)

                # Save all signals and ticks to DB
                db_error = ""
                if DB_AVAILABLE:
                    try:
                        for sig in all_signals:
                            save_all_signal(sig)
                        save_tick(cur, tick.get("bid",0), tick.get("ask",0))
                        _save_best_setups_to_db(all_signals)
                        legacy_resolution = resolve_pending_via_ticks(feed)
                        with state_lock:
                            state["diag"]["legacy_resolution"] = legacy_resolution
                    except Exception as exc:
                        db_error = f"{type(exc).__name__}: {str(exc)[:160]}"
                        log.info(f"[DB] Persistence warning: {db_error}")

                require_feed_identity(feed, cycle_identity)
                if not validate_live_quote(tick)["accepted"]:
                    _block_live_publication("Quote expired during export/database publication")
                    _wait_for_stop(3,event)
                    continue
                with state_lock:
                    if event.is_set():
                        break
                    state["publication_state"] = "READY"
                    state["symbol"] = feed.symbol
                    state["feed_generation"] = cycle_identity[0]
                    state["last_success_monotonic"] = time.monotonic()
                    state["quote_time_utc"] = tick_time.isoformat()
                    state["diag"]["final_entry_blocks"] = final_blocks
                    state["diag"]["final_vote"] = vars(final_vote)
                    state["price"]      = float(cur)
                    state["bid"]        = float(tick["bid"])
                    state["ask"]        = float(tick["ask"])
                    state["spread"]     = float(tick["ask"]-tick["bid"])
                    state["change"]     = round(change, 2) if change is not None else None
                    state["change_pct"] = round(chg_pct, 3) if chg_pct is not None else None
                    state["change_reference"] = day_reference
                    state["change_reference_ready"] = day_reference is not None
                    state["timestamp"]  = datetime.now().strftime("%H:%M:%S")
                    state["signals"]    = all_signals[:40]
                    state["candles"]    = candles_data
                    state["account"]    = account
                    state["connected"]  = True
                    state["scan_count"] += 1
                    state["last_scan_epoch"] = time.time()
                    state["scan_duration_ms"] = round(
                        (time.perf_counter() - cycle_started) * 1000
                    )
                    # Round 76 (Step 2): stage timings so optimisation is
                    # measured, not guessed (fetch vs analysis+writes vs
                    # aggregation/publish remainder).
                    state["diag"]["stage_ms"] = {
                        "fetch": round((fetch_done - cycle_started) * 1000),
                        "analysis_write": round((analysis_done - fetch_done) * 1000),
                        "aggregate_publish": round(
                            (time.perf_counter() - analysis_done) * 1000),
                    }
                    state["timeframes_ready"] = fetch_ok
                    state["radar"]       = radar.to_dict()
                    state["candle_matrix"] = candle_matrix.to_dict()
                    state["fib_fvg"]      = fib_fvg.to_dict()
                    state["fib_fvg_events"] = tracker_snapshot["latest_events"]
                    state["fib_fvg_research"] = fib_research_report
                    state["smc_price_action"] = smc_price_action.to_dict()
                    state["ma_rsi"] = ma_rsi.to_dict()
                    state["mtf_confluence"] = web_confluence
                    state["error"]      = history_warning
                    state["diag"]["db_error"] = db_error
                    state["diag"].update(mt5_connected=True,retry_count=0,retry_in_seconds=None)
                    state["diag"]["lifecycle_watchlist_count"] = len(
                        setup_watchlist + lifecycle_watchlist
                    )
                    state["diag"]["candle_block_count"] = len(web_candle_blocks)
                    state["diag"]["web_vote"] = vars(web_vote)
                    state["diag"]["news_gate"] = {
                        "blocked": web_news.blocked,
                        "reason": web_news.reason,
                    }

                _remember_workspace()
                scan_errors = 0
                _wait_for_stop(SCAN_INTERVAL,event)

            except KeyboardInterrupt:
                event.set()
                break
            except (ValueError, TypeError) as e:
                _block_live_publication(f"Validation failure: {e}")
                log.info(f"[Scanner] Validation blocked: {e}")
                scan_errors = 0
                _wait_for_stop(5,event)
            except Exception as e:
                scan_errors += 1
                log.info(f"[Scanner] Error #{scan_errors}: {e}")
                _block_live_publication(str(e))
                if scan_errors >= 5:
                    log.info("[Scanner] Reconnecting MT5...")
                    feed.disconnect()
                    _wait_for_stop(5,event)
                    if not _connect_web_feed(feed, event):
                        break
                    scan_errors = 0
                _wait_for_stop(5,event)
    except Exception as exc:
        exit_reason = "Scanner worker failed: " + error_text(exc)
        raise
    finally:
        active_error = sys.exc_info()[0] is not None
        _block_live_publication(exit_reason)
        try:
            feed.disconnect()
        except Exception as exc:
            _worker_failure("scanner_cleanup",error_text(exc))
            if not active_error:
                raise  # Normal exit cannot claim a successful native cleanup.


_web_workers = WebWorkers(
    {"scanner":scanner_loop, "paper":_paper_loop, **({"export":_auto_export_loop} if DB_AVAILABLE else {})},
    stop_event=_server_stop,on_failure=_worker_failure,
    on_stop=lambda:_block_live_publication("Web server shutdown requested"),
)


def serve(bind_host,bind_port, *, install_signals=True):
    if not isinstance(bind_host,str) or not bind_host.strip():
        raise ValueError("Web bind host must be nonblank text")
    if not isinstance(bind_port,int) or isinstance(bind_port,bool) or not 1 <= bind_port <= 65535:
        raise ValueError("Web bind port must be an integer from 1 to 65535")
    if not isinstance(install_signals,bool):
        raise ValueError("Web signal ownership flag must be a boolean")
    if not is_loopback_bind(bind_host) and (not isinstance(api_token,str) or len(api_token)<32):
        raise ValueError("Remote web binding requires a BTCUSD_API_TOKEN of at least 32 characters")
    if api_token and (not isinstance(api_token, str) or not api_token.isascii()):
        raise ValueError("BTCUSD_API_TOKEN must contain ASCII characters only")
    log.info(f"[Server] Effective config: {_effective_config()}")
    previous_handlers={}
    stopped=False
    def request_stop(signum,frame):
        _server_stop.set()
        raise KeyboardInterrupt  # Unwind the main server owner, not worker resources.
    try:
        if install_signals:
            if threading.current_thread() is not threading.main_thread():
                raise ValueError("Server signal ownership requires the main thread")
            for sig in (signal.SIGINT,signal.SIGTERM):
                previous_handlers[sig]=signal.getsignal(sig)
                signal.signal(sig,request_stop)
        _block_live_publication("Web workers starting")
        _web_workers.start()
        app.run(host=bind_host,port=bind_port,debug=False,use_reloader=False,threaded=True)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            stopped=_web_workers.stop()
        finally:
            for sig,handler in previous_handlers.items():
                signal.signal(sig,handler)
    if not stopped:
        raise SystemExit("Web worker shutdown was incomplete or degraded; review worker diagnostics")


# ── Entry point ───────────────────────────────────────────────
if __name__ == "__main__":
    bind_host = (
        os.environ.get("BTCUSD_BIND_HOST", "127.0.0.1").strip()
        or "127.0.0.1"
    )
    try:
        bind_port = int(os.environ.get("BTCUSD_PORT", "5000"))
    except (TypeError, ValueError) as exc:
        raise SystemExit("BTCUSD_PORT must be an integer") from exc
    if not 1 <= bind_port <= 65535:
        raise SystemExit("BTCUSD_PORT must be between 1 and 65535")
    if api_token and not api_token.isascii():
        raise SystemExit("BTCUSD_API_TOKEN must contain ASCII characters only")
    if not is_loopback_bind(bind_host) and not api_token:
        raise SystemExit(
            "Refusing non-loopback bind without BTCUSD_API_TOKEN. "
            "Set a strong token or bind to 127.0.0.1."
        )
    if not is_loopback_bind(bind_host) and len(api_token) < 32:
        raise SystemExit(
            "BTCUSD_API_TOKEN must contain at least 32 characters "
            "for non-loopback binding."
        )

    log.info("=" * 54)
    log.info("  BTCUSD Pattern Scanner — Server")
    log.info("=" * 54)
    mt5_status = "OK" if MT5_AVAILABLE else "NOT FOUND — pip install MetaTrader5"
    bt_status  = "OK" if BACKTEST_AVAILABLE else "NOT FOUND"
    log.info(f"  MT5 module  : {mt5_status}")
    log.info(f"  Backtest    : {bt_status}")
    log.info("")

    log.info("  [1] MT5 scanner starting...")
    log.info("  [2] Web server starting...")
    log.info("")
    log.info("  Open browser:  http://localhost:5000")
    log.info("  Backtest:      http://localhost:5000/backtest")
    log.info("")
    log.info("  Press Ctrl+C to stop.")
    log.info("")
    if not api_token:
        # Round 77: standalone runs get a per-process local mutation
        # token (see protect_mutating_api). Generated here, at the real
        # entry point only — serve() itself stays side-effect-free so
        # tests that exercise it don't leak the gate into other tests.
        # The token is printed once so the operator can script against
        # the API; it dies with the process and never applies to
        # browser or desktop flows.
        _local_mutation_token = secrets.token_urlsafe(32)
        log.info("  Local mutation token for Origin-less API calls "
                 f"(X-BTCUSD-API-Token): {_local_mutation_token}")
        log.info("")

    serve(bind_host,bind_port)
