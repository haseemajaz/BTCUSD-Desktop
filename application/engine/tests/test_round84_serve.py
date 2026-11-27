"""Round 84 Bundle 2: server serve() tranche.

Baseline (Round 83 extraction): server.py 88.8% with ~90 of its 149
missed lines in serve() and the __main__ block. serve()'s validation
arms raise before any side effect and are driven directly; the happy
path runs with app.run and the web workers patched out (no socket is
ever bound); the signal-ownership path runs in the test process's main
thread and must restore the previous handlers. The __main__ block
stays untested by design. scanner_loop's two early returns (stop
already set; MT5 unavailable in this environment) ride along.
"""
import signal
import threading
import unittest
from unittest.mock import MagicMock, patch

import server


class ServeValidationTests(unittest.TestCase):
    def test_bind_host_and_port_validation(self):
        for host, port in (("", 5000), ("   ", 5000), (None, 5000),
                           ("127.0.0.1", 0), ("127.0.0.1", 65536),
                           ("127.0.0.1", True), ("127.0.0.1", "5000")):
            with self.assertRaises(ValueError):
                server.serve(host, port, install_signals=False)

    def test_signal_flag_must_be_bool(self):
        with self.assertRaises(ValueError):
            server.serve("127.0.0.1", 5000, install_signals="yes")

    def test_remote_bind_requires_strong_token(self):
        with patch.object(server, "api_token", ""):
            with self.assertRaises(ValueError):
                server.serve("0.0.0.0", 5000, install_signals=False)
        with patch.object(server, "api_token", "x" * 31):
            with self.assertRaises(ValueError):
                server.serve("0.0.0.0", 5000, install_signals=False)

    def test_token_must_be_ascii(self):
        with patch.object(server, "api_token", "tökén" + "x" * 30):
            with self.assertRaises(ValueError):
                server.serve("127.0.0.1", 5000, install_signals=False)


class ServeLifecycleTests(unittest.TestCase):
    def run_serve(self, run_side_effect=None, stop_result=True,
                  install_signals=False):
        workers = MagicMock()
        workers.stop.return_value = stop_result
        with patch.object(server, "_web_workers", workers), \
             patch.object(server, "_block_live_publication"), \
             patch.object(server.app, "run",
                          side_effect=run_side_effect) as run:
            result = server.serve("127.0.0.1", 5001,
                                  install_signals=install_signals)
        return result, workers, run

    def test_happy_path_starts_workers_and_serves(self):
        result, workers, run = self.run_serve()
        self.assertIsNone(result)
        workers.start.assert_called_once()
        workers.stop.assert_called_once()
        _, kwargs = run.call_args
        self.assertEqual(kwargs["port"], 5001)
        self.assertTrue(kwargs["threaded"])

    def test_keyboard_interrupt_is_a_clean_stop(self):
        result, workers, _ = self.run_serve(
            run_side_effect=KeyboardInterrupt)
        self.assertIsNone(result)
        workers.stop.assert_called_once()

    def test_incomplete_worker_stop_raises_system_exit(self):
        with self.assertRaises(SystemExit):
            self.run_serve(stop_result=False)

    def test_signal_ownership_installs_and_restores_handlers(self):
        before = signal.getsignal(signal.SIGINT)
        result, _, _ = self.run_serve(install_signals=True)
        self.assertIsNone(result)
        self.assertEqual(signal.getsignal(signal.SIGINT), before)

    def test_signal_ownership_requires_main_thread(self):
        errors = []

        def target():
            try:
                with patch.object(server, "_web_workers", MagicMock()), \
                     patch.object(server, "_block_live_publication"), \
                     patch.object(server.app, "run"):
                    server.serve("127.0.0.1", 5001, install_signals=True)
            except ValueError as exc:
                errors.append(exc)

        thread = threading.Thread(target=target)
        thread.start()
        thread.join(timeout=10)
        self.assertEqual(len(errors), 1)
        self.assertIn("main thread", str(errors[0]))


class ScannerLoopEarlyReturnTests(unittest.TestCase):
    def test_stop_already_set_returns_immediately(self):
        event = threading.Event()
        event.set()
        self.assertIsNone(server.scanner_loop(event))

    def test_mt5_unavailable_blocks_publication_and_returns(self):
        if server.MT5_AVAILABLE:
            self.skipTest("MT5 is available in this environment")
        with patch.object(server, "_block_live_publication") as block:
            self.assertIsNone(server.scanner_loop(threading.Event()))
        block.assert_called_once()
        self.assertIn("MetaTrader5 not installed",
                      block.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
