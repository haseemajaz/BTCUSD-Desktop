"""Opt-in webhook alert channel (Round 91, Bundle B).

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
"""
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from alerts import AlertDeduplicator, signal_logger

LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
MAX_URL_LENGTH = 2048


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
        "notes": pattern.notes,
        "timestamp": stamp.isoformat() if hasattr(stamp, "isoformat") else None,
    }
    content = (f"BTCUSD {alert['signal']} — {alert['name']} "
               f"[{alert['timeframe']}] Entry ${alert['entry']:,.2f} | "
               f"SL ${alert['stop_loss']:,.2f} | TP ${alert['take_profit']:,.2f} | "
               f"Conf {alert['confidence']:.0f}%")
    return {"event": "btcusd_alert", "content": content, "alert": alert}


class WebhookAlerter:
    """One configured endpoint. Empty URL = disabled (no calls)."""

    def __init__(self, url="", cooldown_minutes=15, opener=None,
                 timeout=5.0, logger=None):
        self._url = validate_webhook_url(url) if url else ""
        self._dedup = AlertDeduplicator(cooldown_minutes=cooldown_minutes)
        self._opener = opener or _default_opener
        self._timeout = timeout
        self._logger = logger or signal_logger

    @property
    def enabled(self):
        return bool(self._url)

    def send(self, pattern):
        """Deliver one alert. Returns True only on a 2xx response."""
        if not self._url:
            return False
        try:
            url = validate_webhook_url(self._url)  # re-validate at delivery
        except ValueError:
            self._logger.warning("Webhook alert skipped: configured URL is invalid")
            return False
        with self._dedup.reserve(pattern) as slot:
            if slot is None:
                return False
            body = json.dumps(build_payload(pattern)).encode("utf-8")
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
                return False
            except Exception as exc:  # network, TLS, timeout, ...
                self._logger.warning("Webhook alert failed: %s",
                                     type(exc).__name__)
                return False
            if not isinstance(status, int) or not 200 <= status < 300:
                self._logger.warning("Webhook alert failed: HTTP %s", status)
                return False
            slot.commit()
            return True
