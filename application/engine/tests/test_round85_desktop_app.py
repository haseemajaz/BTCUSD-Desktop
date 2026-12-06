"""Round 85 Bundle 2: desktop_app's non-GUI slice, tested for real.

desktop_app.py sat at 70.8% because the run() webview orchestration
is GUI-bound — but its safety-relevant core is not: SingleInstance
(the one-app lock the DEMO trader relies on) was previously only ever
exercised through a stub, and SetupAPI/SetupControl (the arming
bridge's single-use confirmation and cancellation semantics) had no
direct tests at all. Here the real fcntl lock is acquired, contended,
released and re-acquired; the API is driven with a fake trader; the
control's supersede/closing rules are pinned. run() itself stays
untested by design.
"""
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

APP = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(APP))
import desktop_app
from desktop_app import SetupAPI, SetupControl, SingleInstance


class SingleInstanceTests(unittest.TestCase):
    def test_acquire_contention_release_reacquire(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "nested" / "app.lock"
            with SingleInstance(path) as first:
                self.assertIsNotNone(first.handle)
                self.assertTrue(path.exists())
                second = SingleInstance(path)
                with self.assertRaises(RuntimeError):
                    second.__enter__()
                self.assertIsNone(second.handle)
            # Released: a fresh acquire succeeds.
            with SingleInstance(path):
                pass

    def test_stale_file_content_does_not_block(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "app.lock"
            path.write_bytes(b"stale")
            with SingleInstance(path):
                pass

    def test_message_non_windows_prints(self):
        import io
        from contextlib import redirect_stderr
        if desktop_app.os.name == "nt":
            self.skipTest("Windows message box path")
        buf = io.StringIO()
        with redirect_stderr(buf):
            desktop_app.message("Title", "body text")
        self.assertIn("Title: body text", buf.getvalue())


class FakeTrader:
    def __init__(self):
        self.armed = []

    def preview(self):
        return {"account": "DEMO"}

    def arm(self, limits, confirmation=None, news_reviewed=None,
            cancel_event=None):
        self.armed.append((limits, confirmation, news_reviewed))
        return "ARMED"


PAYLOAD = {"risk_pct": 0.25, "lot_cap": 1.0, "daily_loss_pct": 1.0,
           "max_trades": 3, "confirmation": "ARM DEMO",
           "news_reviewed": True}


class SetupAPITests(unittest.TestCase):
    def make_api(self, trader=None, stop=None):
        trader = trader or FakeTrader()
        return SetupAPI(lambda: trader, stop=stop), trader

    def test_preview_ok_and_error_mapping(self):
        api, _ = self.make_api()
        result = api.preview()
        self.assertTrue(result["ok"])
        self.assertEqual(result["account"], {"account": "DEMO"})

        def boom():
            raise RuntimeError("no session")
        api2 = SetupAPI(boom)
        self.assertEqual(api2.preview()["error"], "no session")

    def test_preview_after_close_is_rejected(self):
        api, _ = self.make_api()
        api.cancel()
        self.assertFalse(api.preview()["ok"])

    def test_arm_commits_exactly_once(self):
        stops = []
        api, trader = self.make_api(stop=lambda: stops.append(1))
        result = api.arm(dict(PAYLOAD))
        self.assertTrue(result["ok"], result)
        self.assertEqual(len(trader.armed), 1)
        limits = trader.armed[0][0]
        self.assertEqual(limits.risk_pct, 0.25)
        # Single-use: a second arm on the same popup fails.
        self.assertFalse(api.arm(dict(PAYLOAD))["ok"])
        self.assertEqual(len(trader.armed), 1)

    def test_arm_rejects_unexpected_or_missing_fields(self):
        api, trader = self.make_api()
        self.assertFalse(api.arm({"risk_pct": 0.25})["ok"])
        self.assertFalse(api.arm({**PAYLOAD, "extra": 1})["ok"])
        self.assertFalse(api.arm("not-a-dict")["ok"])
        self.assertEqual(trader.armed, [])

    def test_arm_rejects_invalid_limits(self):
        api, trader = self.make_api()
        bad = {**PAYLOAD, "risk_pct": float("nan")}
        self.assertFalse(api.arm(bad)["ok"])
        self.assertEqual(trader.armed, [])

    def test_cancel_before_commit_stops_trading(self):
        stops = []
        api, _ = self.make_api(stop=lambda: stops.append(1))
        api.cancel()
        self.assertEqual(stops, [1])
        self.assertFalse(api.arm(dict(PAYLOAD))["ok"])


class SetupControlTests(unittest.TestCase):
    def test_new_supersedes_previous_event(self):
        control = SetupControl()
        first = control.new()
        second = control.new()
        self.assertTrue(first.is_set())
        self.assertFalse(second.is_set())

    def test_revoke_sets_current_and_closing_is_terminal(self):
        control = SetupControl()
        event = control.new()
        control.revoke()
        self.assertTrue(event.is_set())
        control.revoke(closing=True)
        with self.assertRaises(RuntimeError):
            control.new()


class ExposeSetupTests(unittest.TestCase):
    def test_expose_registers_three_bound_functions(self):
        api, _ = SetupAPITests().make_api()
        exposed = {}

        class FakeWindow:
            def expose(self, *funcs):
                exposed["funcs"] = funcs

        desktop_app.expose_setup(FakeWindow(), api)
        self.assertEqual(len(exposed["funcs"]), 3)
        preview = exposed["funcs"][0]
        self.assertTrue(preview()["ok"])


if __name__ == "__main__":
    unittest.main()
