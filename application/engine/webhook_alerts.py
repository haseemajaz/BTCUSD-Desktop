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
"""
import collections
import json
import queue
import threading
from datetime import datetime, timezone
import urllib.error
import urllib.parse
import urllib.request

from alerts import AlertDeduplicator, signal_logger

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
    if parts.scheme == "http" and parts.hostname.lower() not in LOOPBACK_HOSTS:
        raise ValueError("Webhook URL must use https (http is loopback-only)")
    return url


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
                 timeout=5.0, logger=None, queue_cap=QUEUE_CAP):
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

    @property
    def enabled(self):
        return bool(self._url)

    # -- delivery log / status -------------------------------------
    def _record(self, outcome, status=None, kind="alert"):
        entry = {
            "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "kind": kind,
            "outcome": outcome,
            "http_status": status,
        }
        with self._log_lock:
            self._delivery_log.append(entry)
        return entry

    def status(self):
        """Last-status surface: never contains the URL or any token."""
        with self._log_lock:
            recent = list(self._delivery_log)
        return {
            "enabled": self.enabled,
            "queued": self._queue.qsize(),
            "closed": self._closed,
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
            self._logger.warning("Webhook alert skipped: configured URL is invalid")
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
            self._logger.warning(
                "Webhook alert failed: HTTP %s (redirects are refused)",
                exc.code)
            self._record("http_error", exc.code, kind=kind)
            return False, exc.code
        except Exception as exc:  # network, TLS, timeout, ...
            self._logger.warning("Webhook alert failed: %s",
                                 type(exc).__name__)
            self._record("network_error", kind=kind)
            return False, None
        if not isinstance(status, int) or not 200 <= status < 300:
            self._logger.warning("Webhook alert failed: HTTP %s", status)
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
                    self._logger.warning("Webhook alert failed: %s",
                                         type(exc).__name__)
                    self._record("network_error")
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
            self._logger.warning(
                "Webhook alert dropped: delivery queue is full")
            self._record("dropped_queue_full")
            return False
        return True

    def flush(self, timeout=None):
        """Wait until queued deliveries finish (tests/shutdown)."""
        if self._worker is None:
            return True
        done = threading.Event()

        def _waiter():
            self._queue.join()
            done.set()

        threading.Thread(target=_waiter, daemon=True).start()
        return done.wait(timeout)

    def close(self, timeout=10.0):
        """Stop accepting work, drain (bounded), stop the worker."""
        self._closed = True
        drained = self.flush(timeout=timeout)
        if self._worker is not None and self._worker.is_alive():
            try:
                self._queue.put_nowait(None)
            except queue.Full:
                pass
            self._worker.join(timeout=2.0)
        return drained
