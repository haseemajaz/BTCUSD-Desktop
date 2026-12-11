"""Round 91 Bundle B: opt-in webhook alert channel (W5-style matrix)."""
import io
import json
import unittest
import urllib.error
from datetime import datetime, timezone
from unittest.mock import MagicMock

from patterns import Direction, Pattern, PatternType
from webhook_alerts import WebhookAlerter, build_payload, validate_webhook_url


def pattern(name="Breakout", timeframe="M15"):
    return Pattern(name, PatternType.CHART, Direction.BULLISH, 85.0,
                   timeframe, datetime(2026, 12, 11, tzinfo=timezone.utc),
                   100.0, 99.0, 103.0)


class FakeResponse:
    def __init__(self, status=204):
        self.status = status

    def close(self):
        pass


class ValidateTests(unittest.TestCase):
    def test_valid_https_and_token_in_path(self):
        url = "https://discord.com/api/webhooks/123/secret-token"
        self.assertEqual(validate_webhook_url(url), url)
        self.assertEqual(validate_webhook_url("  " + url + " "), url)

    def test_loopback_http_allowed(self):
        for url in ("http://127.0.0.1:8765/hook", "http://localhost/hook",
                    "http://[::1]/hook"):
            self.assertEqual(validate_webhook_url(url), url)

    def test_userinfo_rejected_without_echoing_secret(self):
        url = "https://user:hunter2@example.com/hook"
        with self.assertRaises(ValueError) as caught:
            validate_webhook_url(url)
        self.assertNotIn("hunter2", str(caught.exception))
        self.assertNotIn("example.com", str(caught.exception))

    def test_http_non_loopback_rejected(self):
        with self.assertRaises(ValueError):
            validate_webhook_url("http://example.com/hook")

    def test_other_schemes_fragments_and_junk_rejected(self):
        for url in ("ftp://example.com/hook", "https://example.com/h#frag",
                    "https://", "", "not a url", "https://exa mple.com/",
                    None, 42, "https://example.com:99999/hook"):
            with self.assertRaises(ValueError, msg=repr(url)):
                validate_webhook_url(url)


class SendTests(unittest.TestCase):
    def alerter(self, opener, url="https://example.com/hook/token"):
        return WebhookAlerter(url, cooldown_minutes=15, opener=opener,
                              logger=MagicMock())

    def test_disabled_makes_no_calls(self):
        opener = MagicMock()
        alerter = WebhookAlerter("", opener=opener, logger=MagicMock())
        self.assertFalse(alerter.enabled)
        self.assertFalse(alerter.send(pattern()))
        opener.assert_not_called()

    def test_invalid_url_rejected_at_load(self):
        with self.assertRaises(ValueError):
            WebhookAlerter("https://user:pass@example.com/hook")

    def test_delivery_posts_payload_and_commits_throttle(self):
        seen = {}

        def opener(request, timeout):
            seen["url"] = request.full_url
            seen["body"] = json.loads(request.data.decode())
            seen["timeout"] = timeout
            return FakeResponse(204)

        alerter = self.alerter(opener)
        self.assertTrue(alerter.send(pattern()))
        self.assertEqual(seen["body"]["event"], "btcusd_alert")
        self.assertEqual(seen["body"]["alert"]["name"], "Breakout")
        self.assertIn("BTCUSD", seen["body"]["content"])
        # Same pattern inside the cooldown: throttled, no second call.
        self.assertFalse(alerter.send(pattern()))
        # A different pattern is not throttled.
        self.assertTrue(alerter.send(pattern(name="Pullback")))

    def test_failed_delivery_does_not_consume_cooldown(self):
        calls = []

        def opener(request, timeout):
            calls.append(1)
            if len(calls) == 1:
                raise urllib.error.URLError("down")
            return FakeResponse(200)

        alerter = self.alerter(opener)
        self.assertFalse(alerter.send(pattern()))
        self.assertTrue(alerter.send(pattern()))

    def test_redirect_refused_and_logged_without_url(self):
        def opener(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 302, "Found",
                                         {}, io.BytesIO(b""))

        logger = MagicMock()
        alerter = WebhookAlerter("https://example.com/hook/secret-token",
                                 opener=opener, logger=logger)
        self.assertFalse(alerter.send(pattern()))
        logged = " ".join(str(c) for c in logger.warning.call_args_list)
        self.assertIn("302", logged)
        self.assertNotIn("secret-token", logged)
        self.assertNotIn("example.com", logged)

    def test_non_2xx_status_is_failure(self):
        alerter = self.alerter(lambda req, timeout: FakeResponse(500))
        self.assertFalse(alerter.send(pattern()))

    def test_url_revalidated_at_delivery(self):
        opener = MagicMock(return_value=FakeResponse(200))
        alerter = self.alerter(opener)
        alerter._url = "https://user:pass@example.com/hook"  # tampered config
        self.assertFalse(alerter.send(pattern()))
        opener.assert_not_called()

    def test_payload_has_no_account_data(self):
        payload = build_payload(pattern())
        text = json.dumps(payload)
        for forbidden in ("login", "account", "password", "server"):
            self.assertNotIn(forbidden, text)


class FireAlertWiringTests(unittest.TestCase):
    def test_fire_alert_calls_webhook_and_swallows_errors(self):
        import alerts
        webhook = MagicMock()
        alerts.fire_alert(pattern(), sound=False, desktop=False,
                          webhook=webhook)
        # Round 92: fire_alert enqueues asynchronously.
        webhook.send_async.assert_called_once()
        webhook.send_async.side_effect = RuntimeError("boom")
        alerts.fire_alert(pattern(), sound=False, desktop=False,
                          webhook=webhook)  # must not raise


if __name__ == "__main__":
    unittest.main()
