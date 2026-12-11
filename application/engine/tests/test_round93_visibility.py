"""Round 93 Bundle A: alert & webhook visibility + queue hardening."""
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import io
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from alert_visibility import (append_delivery_entry, clean_delivery_entry,
                              read_delivery_log, summarize_audit_events)
from patterns import Direction, Pattern, PatternType
from webhook_alerts import WebhookAlerter


def pattern(name="Breakout"):
    return Pattern(name, PatternType.CHART, Direction.BULLISH, 85.0,
                   "M15", datetime(2026, 12, 11, tzinfo=timezone.utc),
                   100.0, 99.0, 103.0)


class FakeResponse:
    def __init__(self, status=204):
        self.status = status

    def close(self):
        pass


def entry(outcome="delivered", status=204, kind="alert"):
    return {"time_utc": "2026-12-11T10:00:00+00:00", "kind": kind,
            "outcome": outcome, "http_status": status}


class DeliveryLogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "data" / "webhook_deliveries.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_append_read_roundtrip_and_bound(self):
        for _ in range(12):
            append_delivery_entry(self.path, entry(), cap=5)
        data = read_delivery_log(self.path, limit=50)
        self.assertTrue(data["exists"])
        self.assertEqual(len(data["entries"]), 5)
        self.assertEqual(data["last"]["outcome"], "delivered")

    def test_url_and_extra_fields_never_persisted(self):
        poisoned = {**entry(), "url": "https://example.com/hook/secret",
                    "token": "secret"}
        append_delivery_entry(self.path, poisoned)
        text = self.path.read_text(encoding="utf-8")
        self.assertNotIn("secret", text)
        self.assertNotIn("example.com", text)
        self.assertEqual(set(json.loads(text)),
                         {"time_utc", "kind", "outcome", "http_status"})

    def test_corrupt_lines_counted_not_fatal(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text(
            "not json\n" + json.dumps(entry()) + "\n"
            + json.dumps({**entry(), "outcome": "evil"}) + "\n",
            encoding="utf-8")
        data = read_delivery_log(self.path)
        self.assertEqual(len(data["entries"]), 1)
        self.assertEqual(data["corrupt_lines"], 2)

    def test_missing_file_and_bad_limit(self):
        data = read_delivery_log(self.path)
        self.assertFalse(data["exists"])
        self.assertEqual(data["entries"], [])
        with self.assertRaises(ValueError):
            read_delivery_log(self.path, limit=0)
        with self.assertRaises(ValueError):
            append_delivery_entry(self.path, {"outcome": "nope"})

    def test_clean_entry_rejects_bad_shapes(self):
        self.assertIsNone(clean_delivery_entry("x"))
        self.assertIsNone(clean_delivery_entry({**entry(), "kind": "x"}))
        self.assertIsNone(clean_delivery_entry(
            {**entry(), "time_utc": "not-a-time"}))
        self.assertIsNone(clean_delivery_entry(
            {**entry(), "http_status": 99}))
        self.assertIsNone(clean_delivery_entry(
            {**entry(), "http_status": True}))


class AuditSummaryTests(unittest.TestCase):
    def rows(self):
        return [
            {"event_type": "health_snapshot", "healthy": True,
             "event_time_utc": "2026-12-11T09:00:00+00:00"},
            {"event_type": "signal_decision", "pattern": "Breakout",
             "timeframe": "M15", "side": "BUY", "grade": "A",
             "ranking_score": 88.0, "entry": 100.0,
             "trade_plan": {"secret": "plan"},
             "event_time_utc": "2026-12-11T10:00:00+00:00",
             "event_hash": "a" * 64},
            {"event_type": "vote_block", "pattern": "Pullback",
             "timeframe": "H1", "signal": "SELL",
             "vote": {"reason": "groups disagree", "internals": [1, 2]},
             "event_time_utc": "2026-12-11T11:00:00+00:00"},
            {"event_type": "paper_admission", "trade_id": 7,
             "portfolio_risk": {"allowed": True, "reason": "admitted"},
             "event_time_utc": "2026-12-11T12:00:00+00:00"},
        ]

    def test_allowlist_newest_first_no_raw_payload(self):
        out = summarize_audit_events(self.rows())
        self.assertEqual([r["event_type"] for r in out],
                         ["paper_admission", "vote_block",
                          "signal_decision"])
        blob = json.dumps(out)
        self.assertNotIn("secret", blob)
        self.assertNotIn("internals", blob)
        self.assertNotIn("event_hash", blob)
        self.assertEqual(out[1]["reason"], "groups disagree")
        self.assertTrue(out[0]["admitted"])

    def test_limit_and_bad_limit(self):
        self.assertEqual(len(summarize_audit_events(self.rows(), limit=1)), 1)
        with self.assertRaises(ValueError):
            summarize_audit_events(self.rows(), limit=0)


class QueueHardeningTests(unittest.TestCase):
    def alerter(self, opener, **kw):
        return WebhookAlerter("https://example.com/hook/secret-token",
                              opener=opener, logger=MagicMock(), **kw)

    def test_raising_logger_cannot_kill_worker_or_strand_queue(self):
        class BadLogger:
            def warning(self, *args):
                raise RuntimeError("logger exploded")

        def opener(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 500, "x",
                                         {}, io.BytesIO(b""))

        hook = WebhookAlerter("https://example.com/hook/token",
                              opener=opener, logger=BadLogger())
        self.assertTrue(hook.send_async(pattern("One")))
        self.assertTrue(hook.send_async(pattern("Two")))
        self.assertTrue(hook.flush(timeout=5))
        outcomes = [e["outcome"] for e in hook.status()["recent"]]
        self.assertEqual(outcomes, ["http_error", "http_error"])
        self.assertTrue(hook.close(timeout=5))

    def test_close_timeout_is_total_budget(self):
        release = threading.Event()

        def opener(request, timeout):
            release.wait(10)
            return FakeResponse(204)

        hook = self.alerter(opener)
        self.assertTrue(hook.send_async(pattern()))
        time.sleep(0.1)  # worker is inside the blocked delivery
        started = time.monotonic()
        drained = hook.close(timeout=0.5)
        elapsed = time.monotonic() - started
        self.assertFalse(drained)
        self.assertLess(elapsed, 1.5)  # was flush + fixed 2s join
        release.set()
        self.assertTrue(hook.flush(timeout=5))

    def test_send_after_close_dropped_and_documented(self):
        hook = self.alerter(lambda r, timeout: FakeResponse(204))
        self.assertTrue(hook.close(timeout=2))
        self.assertFalse(hook.send_async(pattern()))
        self.assertEqual(hook.status()["last"]["outcome"], "dropped_closed")

    def test_persisted_log_survives_new_instance(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "webhook_deliveries.jsonl"
            hook = self.alerter(lambda r, timeout: FakeResponse(204),
                                delivery_log_path=path)
            self.assertTrue(hook.send(pattern()))
            ok, _ = hook.send_test()
            self.assertTrue(ok)
            self.assertTrue(hook.status()["persisted"])
            data = read_delivery_log(path)
            self.assertEqual([e["kind"] for e in data["entries"]],
                             ["alert", "test"])
            self.assertNotIn("secret-token", path.read_text())

    def test_persist_failure_counted_not_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "blocker"
            blocker.write_text("file, not a directory")
            hook = self.alerter(
                lambda r, timeout: FakeResponse(204),
                delivery_log_path=blocker / "log.jsonl")
            self.assertTrue(hook.send(pattern()))
            self.assertGreaterEqual(hook.status()["persist_errors"], 1)


class VisibilityRouteTests(unittest.TestCase):
    def setUp(self):
        import server
        self.server = server
        self.client = server.app.test_client()
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_webhook_status_route_and_error_arms(self):
        append_delivery_entry(
            self.data_dir / "webhook_deliveries.jsonl", entry())
        with patch.object(self.server, "DATA_DIR", self.data_dir):
            ok = self.client.get("/api/webhook/status")
            limited = self.client.get("/api/webhook/status?limit=1")
            bad = self.client.get("/api/webhook/status?limit=0")
            dup = self.client.get("/api/webhook/status?limit=1&limit=2")
            junk = self.client.get("/api/webhook/status?limit=abc")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json["last"]["outcome"], "delivered")
        self.assertNotIn("url", json.dumps(ok.json).lower().replace(
            "the webhook url is never stored", ""))
        self.assertEqual(limited.status_code, 200)
        for response in (bad, dup, junk):
            self.assertEqual(response.status_code, 400)

    def test_webhook_status_missing_log_is_empty_not_error(self):
        with patch.object(self.server, "DATA_DIR", self.data_dir):
            response = self.client.get("/api/webhook/status")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json["exists"])

    def test_alerts_history_route_verified_and_corrupt_503(self):
        from audit_log import AuditLogger
        audit = AuditLogger(self.data_dir / "audit_events.jsonl")
        audit.write("news_block", {"pattern": "Breakout",
                                   "timeframe": "M15", "signal": "BUY",
                                   "reason": "CPI in 10m",
                                   "minutes_to_event": 10})
        with patch.object(self.server, "DATA_DIR", self.data_dir):
            ok = self.client.get("/api/alerts/history")
            bad = self.client.get("/api/alerts/history?limit=999")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json["alerts"][0]["event_type"], "news_block")
        self.assertEqual(ok.json["alerts"][0]["reason"], "CPI in 10m")
        self.assertEqual(bad.status_code, 400)
        # Corrupt the chain: history must fail closed, not show rows.
        with (self.data_dir / "audit_events.jsonl").open("a") as handle:
            handle.write('{"event_type":"news_block","event_hash":"'
                         + "0" * 64 + '"}\n')
        with patch.object(self.server, "DATA_DIR", self.data_dir):
            corrupt = self.client.get("/api/alerts/history")
        self.assertEqual(corrupt.status_code, 503)

    def test_workspace_panel_markers(self):
        text = (Path(__file__).parent.parent / "workspace.html").read_text(
            encoding="utf-8")
        for marker in ('id="alertVisibility"', 'id="webhookStatus"',
                       'id="alertHistory"', "loadAlertVisibility",
                       "/api/webhook/status", "/api/alerts/history"):
            self.assertIn(marker, text)


if __name__ == "__main__":
    unittest.main()
