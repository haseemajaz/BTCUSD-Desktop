"""Round 92 Bundle A: webhook operability (async, log, cap, CLI test)."""
import io
import json
import threading
import time
import unittest
import urllib.error
from contextlib import redirect_stdout
from datetime import datetime, timezone
from unittest.mock import MagicMock

from patterns import Direction, Pattern, PatternType
from webhook_alerts import (MAX_NOTES_LENGTH, WebhookAlerter, build_payload)


def pattern(name="Breakout", notes=""):
    p = Pattern(name, PatternType.CHART, Direction.BULLISH, 85.0,
                "M15", datetime(2026, 12, 11, tzinfo=timezone.utc),
                100.0, 99.0, 103.0)
    p.notes = notes
    return p


class FakeResponse:
    def __init__(self, status=204):
        self.status = status

    def close(self):
        pass


def alerter(opener, **kw):
    return WebhookAlerter("https://example.com/hook/secret-token",
                          opener=opener, logger=MagicMock(), **kw)


class NotesCapTests(unittest.TestCase):
    def test_notes_capped_in_payload(self):
        payload = build_payload(pattern(notes="x" * 5000))
        self.assertLessEqual(len(payload["alert"]["notes"]), MAX_NOTES_LENGTH)
        self.assertTrue(payload["alert"]["notes"].endswith("…"))

    def test_short_and_none_notes_unchanged(self):
        self.assertEqual(build_payload(pattern(notes="hi"))["alert"]["notes"], "hi")
        self.assertEqual(build_payload(pattern(notes=None))["alert"]["notes"], "")


class AsyncTests(unittest.TestCase):
    def test_send_async_does_not_block_on_slow_endpoint(self):
        release = threading.Event()

        def opener(request, timeout):
            release.wait(5)
            return FakeResponse(204)

        hook = alerter(opener)
        started = time.monotonic()
        self.assertTrue(hook.send_async(pattern()))
        self.assertLess(time.monotonic() - started, 1.0)
        release.set()
        self.assertTrue(hook.flush(timeout=5))
        self.assertEqual(hook.status()["last"]["outcome"], "delivered")
        hook.close()

    def test_async_fifo_order_and_dedupe_preserved(self):
        names = []

        def opener(request, timeout):
            names.append(json.loads(request.data.decode())["alert"]["name"])
            return FakeResponse(200)

        hook = alerter(opener)
        for name in ("One", "Two", "One"):  # third is dedupe-throttled
            self.assertTrue(hook.send_async(pattern(name=name)))
        self.assertTrue(hook.flush(timeout=5))
        self.assertEqual(names, ["One", "Two"])
        outcomes = [e["outcome"] for e in hook.status()["recent"]]
        self.assertEqual(outcomes, ["delivered", "delivered", "throttled"])
        hook.close()

    def test_queue_full_drops_and_records(self):
        release = threading.Event()

        def opener(request, timeout):
            release.wait(5)
            return FakeResponse(200)

        hook = alerter(opener, queue_cap=1)
        self.assertTrue(hook.send_async(pattern(name="A")))   # worker picks up / queues
        # Fill until a drop is observed (worker may hold one in flight).
        dropped = False
        for i in range(5):
            if not hook.send_async(pattern(name=f"B{i}")):
                dropped = True
                break
        self.assertTrue(dropped)
        release.set()
        hook.close(timeout=5)
        outcomes = [e["outcome"] for e in hook.status()["recent"]]
        self.assertIn("dropped_queue_full", outcomes)

    def test_disabled_and_closed_enqueue_nothing(self):
        opener = MagicMock()
        hook = WebhookAlerter("", opener=opener, logger=MagicMock())
        self.assertFalse(hook.send_async(pattern()))
        opener.assert_not_called()
        hook2 = alerter(lambda r, timeout: FakeResponse(200))
        hook2.close()
        self.assertFalse(hook2.send_async(pattern()))
        self.assertEqual(hook2.status()["last"]["outcome"], "dropped_closed")

    def test_worker_survives_opener_explosion(self):
        calls = []

        def opener(request, timeout):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("boom")
            return FakeResponse(200)

        hook = alerter(opener)
        hook.send_async(pattern(name="One"))
        hook.send_async(pattern(name="Two"))
        self.assertTrue(hook.flush(timeout=5))
        outcomes = [e["outcome"] for e in hook.status()["recent"]]
        self.assertEqual(outcomes, ["network_error", "delivered"])
        hook.close()


class StatusLogTests(unittest.TestCase):
    def test_status_never_contains_url_or_token(self):
        hook = alerter(lambda r, timeout: FakeResponse(500))
        self.assertFalse(hook.send(pattern()))
        text = json.dumps(hook.status())
        self.assertNotIn("secret-token", text)
        self.assertNotIn("example.com", text)
        last = hook.status()["last"]
        self.assertEqual(last["outcome"], "http_error")
        self.assertEqual(last["http_status"], 500)

    def test_log_is_bounded(self):
        hook = alerter(lambda r, timeout: FakeResponse(200))
        for i in range(60):
            hook.send(pattern(name=f"P{i}"))
        self.assertLessEqual(len(hook.status()["recent"]), 50)


class SendTestTests(unittest.TestCase):
    def test_send_test_payload_and_no_dedupe(self):
        bodies = []

        def opener(request, timeout):
            bodies.append(json.loads(request.data.decode()))
            return FakeResponse(204)

        hook = alerter(opener)
        self.assertEqual(hook.send_test(), (True, 204))
        self.assertEqual(hook.send_test(), (True, 204))  # not throttled
        self.assertEqual(bodies[0]["event"], "btcusd_webhook_test")
        self.assertIn("test", bodies[0]["content"].lower())
        self.assertEqual(hook.status()["last"]["kind"], "test")

    def test_send_test_disabled_and_redirect(self):
        hook = WebhookAlerter("", opener=MagicMock(), logger=MagicMock())
        self.assertEqual(hook.send_test(), (False, None))

        def opener(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 302, "Found",
                                         {}, io.BytesIO(b""))

        hook2 = alerter(opener)
        self.assertEqual(hook2.send_test(), (False, 302))


class CliTestTests(unittest.TestCase):
    """run_webhook_test lives in scanner.py (not importable: MT5).
    Exec just that function with a fake factory, AST-seam style."""

    def _run(self, url, factory=None):
        import ast
        import pathlib
        source = pathlib.Path(__file__).with_name("..").joinpath(
            "scanner.py").resolve().read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(n for n in tree.body
                    if isinstance(n, ast.FunctionDef)
                    and n.name == "run_webhook_test")
        from runtime_utils import resolve_project_path
        env = {"WebhookAlerter": WebhookAlerter,
               "resolve_project_path": resolve_project_path}
        exec(compile(ast.Module(body=[node], type_ignores=[]),
                     "scanner.py", "exec"), env)
        out = io.StringIO()
        with redirect_stdout(out):
            code = env["run_webhook_test"](url, alerter_factory=factory)
        return code, out.getvalue()

    def test_missing_and_invalid_url_exit_2_without_echo(self):
        code, out = self._run("")
        self.assertEqual(code, 2)
        code, out = self._run("https://user:hunter2@example.com/hook")
        self.assertEqual(code, 2)
        self.assertNotIn("hunter2", out)
        self.assertNotIn("example.com", out)

    def test_delivered_exit_0_failed_exit_1(self):
        ok_factory = lambda url, **kw: alerter(lambda r, timeout: FakeResponse(204))
        code, out = self._run("https://example.com/hook/secret-token",
                              factory=ok_factory)
        self.assertEqual(code, 0)
        self.assertNotIn("secret-token", out)
        bad_factory = lambda url, **kw: alerter(lambda r, timeout: FakeResponse(500))
        code, out = self._run("https://example.com/hook/secret-token",
                              factory=bad_factory)
        self.assertEqual(code, 1)
        self.assertIn("500", out)
        self.assertNotIn("secret-token", out)


if __name__ == "__main__":
    unittest.main()
