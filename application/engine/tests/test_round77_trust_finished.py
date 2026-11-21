"""Round 77 Bundle 2 (Trust, finished) regression tests.

Pins: the CSP reporting endpoint the report-only policy always needed,
the standalone local-mutation-token model, the DNS-rebinding Host
guard, the remote gate covering pages, path-free API errors, the
bootstrap code's TTL + locked single-use exchange, and user-reachable
bundle CLIs + desktop menu actions.
"""
from __future__ import annotations

import sqlite3
import sys
import tempfile
import time
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from types import SimpleNamespace as NS

ENGINE = Path(__file__).resolve().parent.parent
APP = ENGINE.parent
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(APP))

import server  # noqa: E402
import state_bundle  # noqa: E402
import support_bundle  # noqa: E402


class CspReportTests(unittest.TestCase):
    def test_report_counted_and_surfaced(self):
        with server.app.test_client() as client:
            before = client.get("/api/system/status").get_json()["csp_reports"]["count"]
            resp = client.post("/csp-report", json=[{
                "csp-report": {"violated-directive": "script-src 'self'",
                               "blocked-uri": "inline"}}])
            self.assertEqual(resp.status_code, 204)
            after = client.get("/api/system/status").get_json()["csp_reports"]
            self.assertEqual(after["count"], before + 1)
            self.assertEqual(after["last"][-1]["blocked"], "inline")

    def test_policy_points_at_report_endpoint(self):
        with server.app.test_client() as client:
            policy = client.get("/").headers.get("Content-Security-Policy-Report-Only", "")
            self.assertIn("report-uri /csp-report", policy)


class StandaloneGateTests(unittest.TestCase):
    def test_rebinding_host_rejected(self):
        with server.app.test_client() as client:
            resp = client.get("/api/ping", headers={"Host": "evil.example.com"})
            self.assertEqual(resp.status_code, 403)
            self.assertNotEqual(
                client.get("/api/ping", headers={"Host": "localhost"}).status_code, 403)

    def test_remote_page_read_requires_token(self):
        with server.app.test_client() as client:
            resp = client.get("/", environ_base={"REMOTE_ADDR": "203.0.113.9"})
            self.assertEqual(resp.status_code, 401)

    def test_originless_mutation_needs_local_token(self):
        old = server._local_mutation_token
        server._local_mutation_token = "t" * 40
        try:
            with server.app.test_client() as client:
                denied = client.post("/api/db/clear", json={})
                self.assertEqual(denied.status_code, 401)
                allowed = client.post(
                    "/api/db/clear", json={},
                    headers={"X-BTCUSD-API-Token": "t" * 40})
                self.assertNotEqual(allowed.status_code, 401)
        finally:
            server._local_mutation_token = old

    def test_public_error_strips_paths(self):
        exc = OSError(f"cannot open {server.DATA_DIR}/scanner.db")
        self.assertNotIn(str(server.DATA_DIR), server._public_error(exc))
        self.assertIn("<app>", server._public_error(exc))


class BootstrapTtlTests(unittest.TestCase):
    def _host(self):
        from flask import Flask
        from desktop_host import DesktopHost
        stub = NS(app=Flask(__name__),
                  _web_workers=NS(start=lambda: None, stop=lambda: True),
                  stop=lambda: True)
        host = DesktopHost(stub, lambda: {"armed": False, "reason": "test"})
        host.start()
        self.addCleanup(host.close)
        return host

    def _open(self, url):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), NoRedirect())
        return opener.open(url, timeout=5)

    def test_expired_code_rejected(self):
        host = self._host()
        host._bootstrap_created = time.monotonic() - (host.BOOTSTRAP_TTL_SECONDS + 60)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._open(host.url)
        self.assertEqual(ctx.exception.code, 403)

    def test_fresh_code_still_exchanges(self):
        host = self._host()
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._open(host.url)
        # The exchange itself succeeded: a 302 to /workspace with the
        # session cookie (the stub app has no /workspace route to serve).
        self.assertEqual(ctx.exception.code, 302)
        self.assertIn("btcusd_desktop=", ctx.exception.headers.get("Set-Cookie", ""))


class BundleCliTests(unittest.TestCase):
    def _state(self, base: Path):
        data, runtime = base / "data", base / ".runtime"
        (runtime / "trading").mkdir(parents=True)
        data.mkdir(parents=True)
        conn = sqlite3.connect(data / "scanner.db")
        conn.execute("CREATE TABLE t (x INTEGER)")
        conn.execute("INSERT INTO t VALUES (7)")
        conn.commit()
        conn.close()
        (data / "demo-risk-k.json").write_text("{}", encoding="utf-8")
        return data, runtime

    def test_state_bundle_cli_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            data, runtime = self._state(base / "src")
            bundle = base / "b.zip"
            rc = state_bundle.main(["--data-dir", str(data),
                                    "--runtime-dir", str(runtime),
                                    "export", str(bundle)])
            self.assertEqual(rc, 0)
            self.assertEqual(state_bundle.main(["verify", str(bundle)]), 0)
            out_data, out_runtime = base / "dst-data", base / "dst-runtime"
            rc = state_bundle.main(["--data-dir", str(out_data),
                                    "--runtime-dir", str(out_runtime),
                                    "import", str(bundle)])
            self.assertEqual(rc, 0)
            self.assertTrue((out_data / "demo-risk-k.json").is_file())

    def test_support_bundle_cli(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            logs = base / "logs"
            logs.mkdir()
            (logs / "session.log").write_text("account=12345678\n", encoding="utf-8")
            dest = base / "support.zip"
            rc = support_bundle.main([str(dest), "--logs-dir", str(logs)])
            self.assertEqual(rc, 0)
            self.assertTrue(dest.is_file())

    def test_desktop_menu_wires_bundles(self):
        text = (APP / "desktop_app.py").read_text(encoding="utf-8")
        self.assertIn("Back up state…", text)
        self.assertIn("Save support bundle…", text)
        self.assertIn("state_bundle.export_bundle", text)
        self.assertIn("support_bundle.create_support_bundle", text)


if __name__ == "__main__":
    unittest.main()
