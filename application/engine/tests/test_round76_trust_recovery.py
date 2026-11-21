"""Round 76 Trust & Recovery regression tests.

Covers: the verified state bundle (export/verify/import-refuses-overwrite),
the redacted support bundle, the application-layer manifest + ZIP content
audit in the release builder, and the desktop host's one-time bootstrap
code exchange (the URL token is no longer the session cookie).
"""
import importlib.util
import json
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace as NS

ENGINE = Path(__file__).resolve().parent.parent
ROOT = ENGINE.parent.parent
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(ENGINE.parent))

import state_bundle  # noqa: E402
import support_bundle  # noqa: E402


def _make_db(path, table="t"):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute(f"CREATE TABLE {table} (x INTEGER)")
    conn.execute(f"INSERT INTO {table} VALUES (42)")
    conn.commit()
    conn.close()


def _load_builder():
    spec = importlib.util.spec_from_file_location(
        "build_release", ROOT / "scripts" / "build_release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestStateBundle(unittest.TestCase):
    def _state(self, base):
        data = base / "data"
        runtime = base / ".runtime"
        _make_db(data / "scanner.db")
        _make_db(data / "super_agent.db")
        _make_db(data / "paper-auto.sqlite3")
        (data / "audit_events.jsonl").write_text('{"event": 1}\n', encoding="utf-8")
        _make_db(runtime / "trading" / "demo-execution.sqlite3")
        (runtime / "trading" / "demo-risk-2026-11-21.json").write_text("{}", encoding="utf-8")
        return data, runtime

    def test_export_verify_import_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            data, runtime = self._state(base / "src")
            bundle = base / "state.zip"
            manifest = state_bundle.export_bundle(bundle, data_dir=data, runtime_dir=runtime)
            names = {e["name"] for e in manifest["entries"]}
            self.assertEqual(names, {"scanner.db", "super_agent.db", "paper-auto.sqlite3",
                                     "audit_events.jsonl", "demo-execution.sqlite3",
                                     "trading/demo-risk-2026-11-21.json"})
            result = state_bundle.verify_bundle(bundle)
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["checked"], 6)
            out_data, out_runtime = base / "dst" / "data", base / "dst" / ".runtime"
            imported = state_bundle.import_bundle(bundle, data_dir=out_data, runtime_dir=out_runtime)
            self.assertEqual(len(imported["imported"]), 6)
            conn = sqlite3.connect(out_data / "scanner.db")
            self.assertEqual(conn.execute("SELECT x FROM t").fetchone()[0], 42)
            conn.close()
            # Second import into the now-populated state must refuse.
            with self.assertRaises(FileExistsError):
                state_bundle.import_bundle(bundle, data_dir=out_data, runtime_dir=out_runtime)

    def test_tampered_bundle_fails_verification(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            data, runtime = self._state(base / "src")
            bundle = base / "state.zip"
            state_bundle.export_bundle(bundle, data_dir=data, runtime_dir=runtime)
            with zipfile.ZipFile(bundle) as zf:
                contents = {n: zf.read(n) for n in zf.namelist()}
            contents["audit_events.jsonl"] = b'{"event": 999}\n'
            bad = base / "bad.zip"
            with zipfile.ZipFile(bad, "w") as zf:
                for name, blob in contents.items():
                    zf.writestr(name, blob)
            self.assertFalse(state_bundle.verify_bundle(bad)["ok"])
            with self.assertRaises(ValueError):
                state_bundle.import_bundle(bad, data_dir=base / "d2", runtime_dir=base / "r2")


class TestSupportBundle(unittest.TestCase):
    def test_bundle_is_redacted_and_db_free(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            engine = base / "engine"
            (engine / "data").mkdir(parents=True)
            logs = base / "logs"
            logs.mkdir()
            (logs / "session.log").write_text(
                "[MT5] Account : #12345678  Server: Broker-Live  Balance: 10025.50 USD\n"
                "scanner started\n", encoding="utf-8")
            dest = base / "support.zip"
            summary = support_bundle.create_support_bundle(
                dest, engine_dir=engine, runtime_dir=base / ".runtime", logs_dir=logs)
            self.assertEqual(summary["logs_included"], ["session.log"])
            with zipfile.ZipFile(dest) as zf:
                names = zf.namelist()
                self.assertFalse(any(n.endswith((".db", ".sqlite3")) for n in names))
                text = zf.read("logs/session.log").decode()
                diag = json.loads(zf.read("diagnostics.json"))
            self.assertNotIn("12345678", text)
            self.assertNotIn("10025.50", text)
            self.assertNotIn("Broker-Live", text)
            self.assertIn("build", diag)
            self.assertIn("application_manifest", diag["integrity"]["checks"])


class TestBuilderTrustItems(unittest.TestCase):
    def test_app_manifest_roundtrip(self):
        builder = _load_builder()
        import integrity_check
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for rel in builder.APP_MANIFEST_PATHS:
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"content of {rel}\n", encoding="utf-8")
            builder.ROOT = root
            self.assertEqual(builder.regenerate_app_manifest(),
                             len(builder.APP_MANIFEST_PATHS))
            self.assertTrue(integrity_check.verify_manifest(root)["ok"])
            (root / "application" / "auto_trader.py").write_text("tampered\n", encoding="utf-8")
            self.assertFalse(integrity_check.verify_manifest(root)["ok"])

    def test_generated_state_detection(self):
        builder = _load_builder()
        self.assertTrue(builder._is_generated_state(Path("application/engine/data/scanner.db")))
        self.assertTrue(builder._is_generated_state(Path("application/engine/logs/x.log")))
        self.assertTrue(builder._is_generated_state(Path("application/engine/data/latest_signals.json")))
        self.assertFalse(builder._is_generated_state(Path("application/engine/data/news_calendar.example.csv")))
        self.assertFalse(builder._is_generated_state(Path("application/engine/server.py")))

    def test_audit_zip_rejects_state(self):
        builder = _load_builder()
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.zip"
            with zipfile.ZipFile(bad, "w") as zf:
                zf.writestr("application/engine/data/scanner.db", b"x")
            with self.assertRaises(SystemExit):
                builder.audit_zip(bad)


class TestBootstrapExchange(unittest.TestCase):
    def test_bootstrap_code_is_not_a_session_credential(self):
        from flask import Flask
        from desktop_host import DesktopHost
        app = Flask("r76-host")
        app.add_url_rule("/", view_func=lambda: "<html><body>ok</body></html>")
        host = DesktopHost(NS(app=app, _web_workers=NS(start=lambda: None, stop=lambda: True)),
                           lambda: dict(armed=False, reason="test"))
        try:
            base = host.origin
            client = app.test_client()
            self.assertEqual(client.get("/desktop/bootstrap/" + host.bootstrap_code,
                                        base_url=base).status_code, 302)
            # Fresh clients with the cookie planted for the exact host:
            # neither the bootstrap code nor the internal health secret is a
            # session credential; only the exchanged session secret is.
            # (A raw Cookie header is overwritten by the test client's jar,
            # and set_cookie's default domain does not match 127.0.0.1.)
            for value, expected in ((host.bootstrap_code, 403), (host.secret, 403),
                                    (host.session_secret, 200)):
                fresh = app.test_client()
                fresh.set_cookie("btcusd_desktop", value, domain="127.0.0.1")
                response = fresh.get("/", base_url=base)
                self.assertEqual(response.status_code, expected, value[:6])
        finally:
            host.close()


if __name__ == "__main__":
    unittest.main()
