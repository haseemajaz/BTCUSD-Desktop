"""Opt-in webhook alert channel (Round 91 Bundle B; Round 92 Bundle A operability).

Outbound notification only: nothing here can place, modify, or close
an order. The channel is off until a URL is configured. Safety shape
(ported from the XAUUSD W5 matrix):

- URL validated at load (construction) AND again at delivery.
- https required; plain http only for loopback (local testing).
- Credential-bearing URLs (userinfo) rejected; no URL — and therefore
  no token-in-path — is ever written to a log.
- Redirects are refused, never followed (a 3xx is a failure).
- Throttled through the existing AlertDeduplicator; the cooldown is
  consumed only after a 2xx delivery.
- Round 92: delivery runs on a bounded FIFO worker queue so a slow
  endpoint never blocks the scanner alert path; a delivery log
  (time, outcome, HTTP status — never the URL) backs status();
  payload notes are capped; send_test() exercises the same path.
- Round 93: the delivery log optionally persists to a bounded file
  under the data dir so the server can show it after the scanner
  process exits; logger/record faults can never kill the worker;
  close() timeout is a total budget.
"""
import collections
import ipaddress
import json
import time
import queue
import threading
from datetime import datetime, timezone
import urllib.error
import urllib.parse
import urllib.request

from alerts import AlertDeduplicator, signal_logger
from alert_visibility import append_delivery_entry

LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
MAX_URL_LENGTH = 2048
MAX_NOTES_LENGTH = 500
DELIVERY_LOG_CAP = 50
QUEUE_CAP = 32


def validate_webhook_url(url):
    """Return the stripped URL or raise ValueError. Error messages
    never echo the URL, so a token cannot leak through an exception."""
    if not isinstance(url, str):
        raise ValueError("Webhook URL must be text")
    url = url.strip()
    if not url:
        raise ValueError("Webhook URL is empty")
    if len(url) > MAX_URL_LENGTH:
        raise ValueError("Webhook URL is too long")
    if any(ord(ch) <= 0x20 or ord(ch) == 0x7F for ch in url):
        raise ValueError("Webhook URL contains whitespace or control characters")
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port  # raises on a malformed port
    except ValueError as exc:
        raise ValueError("Webhook URL is malformed") from exc
    if parts.scheme not in ("https", "http"):
        raise ValueError("Webhook URL must use https")
    if not parts.hostname:
        raise ValueError("Webhook URL has no host")
    if parts.username or parts.password:
        raise ValueError("Webhook URL must not contain credentials")
    if parts.fragment:
        raise ValueError("Webhook URL must not contain a fragment")
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Webhook URL port is out of range")
    if parts.scheme == "http" and not _is_loopback_host(parts.hostname):
        raise ValueError("Webhook URL must use https (http is loopback-only)")
    return url


def _is_loopback_host(hostname):
    """True for a loopback host: a name in the allowlist, or any
    address spelling of a loopback address. Round 127 B15
    (Round 127 P2m): the allowlist was a string set, so the
    expanded IPv6 loopback (0:0:0:0:0:0:0:1) and the IPv4-mapped
    form (::ffff:127.0.0.1) were refused while [::1] was accepted.
    ipaddress.is_loopback alone does not cover the mapped form —
    it is False for ::ffff:127.0.0.1 — so the mapped IPv4 address
    is checked too."""
    host = hostname.lower()
    if host in LOOPBACK_HOSTS:
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    if address.is_loopback:
        return True
    mapped = getattr(address, "ipv4_mapped", None)
    return mapped is not None and mapped.is_loopback


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # refuse: urllib then raises HTTPError for the 3xx


def _default_opener(request, timeout):
    opener = urllib.request.build_opener(_NoRedirect)
    return opener.open(request, timeout=timeout)


def _cap_notes(notes):
    text = "" if notes is None else str(notes)
    if len(text) <= MAX_NOTES_LENGTH:
        return text
    return text[:MAX_NOTES_LENGTH - 1] + "…"


def build_payload(pattern):
    """The alert's existing fields, plus a Discord-compatible content
    line. No account, login, or filesystem data is included."""
    stamp = getattr(pattern, "timestamp", None)
    alert = {
        "signal": pattern.signal,
        "name": pattern.name,
        "timeframe": pattern.timeframe,
        "direction": pattern.direction.value,
        "confidence": pattern.confidence,
        "entry": pattern.entry,
        "stop_loss": pattern.stop_loss,
        "take_profit": pattern.take_profit,
        "rr": pattern.rr,
        "notes": _cap_notes(pattern.notes),
        "timestamp": stamp.isoformat() if hasattr(stamp, "isoformat") else None,
    }
    content = (f"BTCUSD {alert['signal']} — {alert['name']} "
               f"[{alert['timeframe']}] Entry ${alert['entry']:,.2f} | "
               f"SL ${alert['stop_loss']:,.2f} | TP ${alert['take_profit']:,.2f} | "
               f"Conf {alert['confidence']:.0f}%")
    return {"event": "btcusd_alert", "content": content, "alert": alert}


class WebhookAlerter:
    """One configured endpoint. Empty URL = disabled (no calls).

    send() delivers synchronously (CLI/test path). send_async()
    enqueues onto a bounded FIFO queue drained by one daemon worker,
    so ordering and dedupe semantics match send() while the caller
    never waits on the network. close() stops accepting work and
    waits (bounded) for the queue to drain.
    """

    def __init__(self, url="", cooldown_minutes=15, opener=None,
                 timeout=5.0, logger=None, queue_cap=QUEUE_CAP,
                 delivery_log_path=None):
        self._url = validate_webhook_url(url) if url else ""
        self._dedup = AlertDeduplicator(cooldown_minutes=cooldown_minutes)
        self._opener = opener or _default_opener
        self._timeout = timeout
        self._logger = logger or signal_logger
        self._queue = queue.Queue(maxsize=max(1, int(queue_cap)))
        self._worker = None
        self._worker_lock = threading.Lock()
        self._closed = False
        self._log_lock = threading.Lock()
        self._delivery_log = collections.deque(maxlen=DELIVERY_LOG_CAP)
        # Round 93: optional bounded persisted log (data dir). The URL
        # is never written to it; entries are allowlisted on write.
        self._delivery_log_path = delivery_log_path
        self._persist_errors = 0

    @property
    def enabled(self):
        return bool(self._url)

    # -- delivery log / status -------------------------------------
    def _safe_log(self, message, *args):
        """A raising logger must never kill delivery or the worker
        (Round 93 probe: it stranded the whole queue)."""
        try:
            self._logger.warning(message, *args)
        except Exception:
            pass

    def _record(self, outcome, status=None, kind="alert"):
        entry = {
            "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "kind": kind,
            "outcome": outcome,
            "http_status": status,
        }
        with self._log_lock:
            self._delivery_log.append(entry)
        if self._delivery_log_path is not None:
            try:
                append_delivery_entry(self._delivery_log_path, entry)
            except Exception:
                # Persistence is visibility, not delivery: count the
                # fault for status() and keep delivering.
                with self._log_lock:
                    self._persist_errors += 1
        return entry

    def status(self):
        """Last-status surface: never contains the URL or any token."""
        with self._log_lock:
            recent = list(self._delivery_log)
        return {
            "enabled": self.enabled,
            "queued": self._queue.qsize(),
            "closed": self._closed,
            "persisted": self._delivery_log_path is not None,
            "persist_errors": self._persist_errors,
            "last": recent[-1] if recent else None,
            "recent": recent,
        }

    # -- synchronous delivery --------------------------------------
    def _deliver(self, payload, kind="alert"):
        """POST one payload through the full validation path.
        Returns (ok, http_status_or_None)."""
        try:
            url = validate_webhook_url(self._url)  # re-validate at delivery
        except ValueError:
            self._safe_log("Webhook alert skipped: configured URL is invalid")
            self._record("invalid_url", kind=kind)
            return False, None
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url, data=body, method="POST",
            headers={"Content-Type": "application/json",
                     "User-Agent": "BTCUSD-Desktop webhook alerts"})
        try:
            response = self._opener(request, timeout=self._timeout)
            status = getattr(response, "status", None)
            if status is None and hasattr(response, "getcode"):
                status = response.getcode()
            close = getattr(response, "close", None)
            if callable(close):
                close()
        except urllib.error.HTTPError as exc:
            # Includes refused redirects (3xx). Status only, no URL.
            self._safe_log(
                "Webhook alert failed: HTTP %s (redirects are refused)",
                exc.code)
            self._record("http_error", exc.code, kind=kind)
            return False, exc.code
        except Exception as exc:  # network, TLS, timeout, ...
            self._safe_log("Webhook alert failed: %s",
                                 type(exc).__name__)
            self._record("network_error", kind=kind)
            return False, None
        if not isinstance(status, int) or not 200 <= status < 300:
            self._safe_log("Webhook alert failed: HTTP %s", status)
            self._record("http_error", status if isinstance(status, int) else None,
                         kind=kind)
            return False, status if isinstance(status, int) else None
        self._record("delivered", status, kind=kind)
        return True, status

    def send(self, pattern):
        """Deliver one alert synchronously. True only on a 2xx."""
        if not self._url:
            return False
        with self._dedup.reserve(pattern) as slot:
            if slot is None:
                self._record("throttled")
                return False
            ok, _status = self._deliver(build_payload(pattern))
            if ok:
                slot.commit()
            return ok

    def send_test(self):
        """One test payload through the same validation/delivery path
        (no dedupe). Returns (ok, http_status_or_None)."""
        if not self._url:
            return False, None
        payload = {
            "event": "btcusd_webhook_test",
            "content": ("BTCUSD Desktop webhook test — if you can read "
                        "this, alert delivery is configured correctly."),
            "alert": {"signal": "TEST", "name": "Webhook test",
                      "timeframe": "—", "notes": "Test message only; "
                      "not a trading signal."},
        }
        return self._deliver(payload, kind="test")

    # -- asynchronous delivery -------------------------------------
    def _ensure_worker(self):
        with self._worker_lock:
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(
                    target=self._drain, name="webhook-alerts", daemon=True)
                self._worker.start()

    def _drain(self):
        while True:
            item = self._queue.get()
            try:
                if item is None:  # shutdown sentinel
                    return
                try:
                    self.send(item)
                except Exception as exc:  # worker must survive anything
                    self._safe_log("Webhook alert failed: %s",
                                   type(exc).__name__)
                    try:
                        self._record("network_error")
                    except Exception:
                        pass
            finally:
                self._queue.task_done()

    def send_async(self, pattern):
        """Enqueue one alert; never blocks on the network. Returns
        True when queued, False when disabled/closed/queue-full."""
        if not self._url:
            return False
        if self._closed:
            self._record("dropped_closed")
            return False
        self._ensure_worker()
        try:
            self._queue.put_nowait(pattern)
        except queue.Full:
            self._safe_log(
                "Webhook alert dropped: delivery queue is full")
            self._record("dropped_queue_full")
            return False
        return True

    def flush(self, timeout=None):
        """Wait until queued deliveries finish (tests/shutdown).
        Restarts a dead worker first so queued items cannot strand."""
        if self._worker is None:
            return self._queue.empty()
        if not self._worker.is_alive() and not self._queue.empty():
            self._ensure_worker()
        done = threading.Event()

        def _waiter():
            self._queue.join()
            done.set()

        threading.Thread(target=_waiter, daemon=True).start()
        return done.wait(timeout)

    def close(self, timeout=10.0):
        """Stop accepting work and drain within a TOTAL budget of
        ``timeout`` seconds (Round 93: previously flush budget plus a
        fixed 2s join). Returns True only when the queue drained.
        Items still queued at the deadline may deliver afterwards on
        the daemon worker — close() returning False is the signal
        that shutdown did not wait for them; send_async() after
        close() is always dropped."""
        self._closed = True
        deadline = time.monotonic() + max(0.0, float(timeout))
        drained = self.flush(timeout=max(0.0, deadline - time.monotonic()))
        if self._worker is not None and self._worker.is_alive():
            try:
                self._queue.put_nowait(None)
            except queue.Full:
                # Queue still full of undelivered items: queue the
                # sentinel behind them so the worker exits after the
                # backlog instead of blocking on get() forever.
                threading.Thread(target=self._queue.put, args=(None,),
                                 name="webhook-alerts-stop",
                                 daemon=True).start()
            self._worker.join(timeout=max(0.0, deadline - time.monotonic()))
        return drained
