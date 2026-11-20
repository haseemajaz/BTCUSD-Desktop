import hashlib
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import audit_log
import database
import integrity_check
import runtime_utils
try:
    import server
except ModuleNotFoundError as exc:
    if exc.name != "flask":
        raise
    server = None


class V36SecurityIntegrityTests(unittest.TestCase):
    @unittest.skipUnless(server is not None, "Flask is not installed")
    def test_options_request_cannot_start_backtest(self):
        with server.app.test_client() as client:
            with patch.object(server.threading.Thread, "start") as start:
                response = client.open("/api/backtest/run", method="OPTIONS")
        self.assertIn(response.status_code, (200, 204))
        start.assert_not_called()

    def test_configured_api_token_protects_mutations(self):
        self.assertTrue(runtime_utils.valid_api_token("correct-token", "correct-token"))
        self.assertFalse(runtime_utils.valid_api_token("correct-token", "wrong-token"))
        self.assertFalse(runtime_utils.valid_api_token("correct-token", ""))
        self.assertFalse(runtime_utils.valid_api_token("", "anything"))

    def test_non_loopback_detection_is_strict(self):
        self.assertTrue(runtime_utils.is_loopback_bind("127.0.0.1"))
        self.assertTrue(runtime_utils.is_loopback_bind("::1"))
        self.assertTrue(runtime_utils.is_loopback_bind("localhost"))
        self.assertFalse(runtime_utils.is_loopback_bind("0.0.0.0"))
        self.assertFalse(runtime_utils.is_loopback_bind("192.168.1.20"))

    def test_mutation_origin_blocks_dns_rebinding(self):
        self.assertTrue(runtime_utils.safe_mutation_origin(
            "http://localhost:5000", "http://127.0.0.1:5000/"
        ))
        self.assertFalse(runtime_utils.safe_mutation_origin(
            "http://attacker.test:5000", "http://attacker.test:5000/"
        ))
        self.assertFalse(runtime_utils.safe_mutation_origin(
            "http://localhost:4000", "http://127.0.0.1:5000/"
        ))
        self.assertTrue(runtime_utils.safe_mutation_origin(
            "https://approved.example", "http://10.0.0.2:5000/",
            "https://approved.example",
        ))

    @unittest.skipUnless(server is not None, "Flask is not installed")
    def test_browser_dns_rebinding_mutation_is_rejected(self):
        with patch.object(server, "api_token", ""), patch.object(
            server, "cors_origin", ""
        ), server.app.test_client() as client:
            response = client.post(
                "/api/db/clear",
                headers={
                    "Host": "attacker.test:5000",
                    "Origin": "http://attacker.test:5000",
                },
                json={},
            )
            self.assertEqual(response.status_code, 403)
            local = client.post(
                "/api/db/clear",
                headers={
                    "Host": "localhost:5000",
                    "Origin": "http://localhost:5000",
                },
                json={},
            )
            self.assertEqual(local.status_code, 400)

    @unittest.skipUnless(server is not None, "Flask is not installed")
    def test_api_unavailable_and_conflict_status_codes(self):
        with server.app.test_client() as client:
            with patch.object(server, "MT5_AVAILABLE", False):
                response = client.post("/api/backtest/run")
                self.assertEqual(response.status_code, 503)
            with patch.object(server, "MT5_AVAILABLE", True):
                with server.bt_lock:
                    old_running = server.bt_state["running"]
                    server.bt_state["running"] = True
                try:
                    response = client.post("/api/backtest/run")
                    self.assertEqual(response.status_code, 409)
                finally:
                    with server.bt_lock:
                        server.bt_state["running"] = old_running
            with patch.object(server, "DB_AVAILABLE", False):
                self.assertEqual(client.get("/api/db/stats").status_code, 503)
                self.assertEqual(
                    client.get("/api/db/backtest").status_code, 503
                )

    @unittest.skipUnless(server is not None, "Flask is not installed")
    def test_system_status_survives_non_finite_runtime_state(self):
        with server.state_lock:
            before = dict(server.state)
            server.state["last_scan_epoch"] = float("nan")
            server.state["scan_duration_ms"] = float("inf")
            server.state["timeframes_ready"] = float("inf")
        try:
            with server.app.test_client() as client:
                response = client.get("/api/system/status")
                self.assertEqual(response.status_code, 200)
                payload = response.get_json()
                self.assertTrue(payload["stale"])
                self.assertIsNone(payload["scan_duration_ms"])
                self.assertEqual(payload["timeframes_ready"], 0)
        finally:
            with server.state_lock:
                server.state.clear()
                server.state.update(before)

    def test_server_source_contract_has_preflight_token_and_remote_guards(self):
        source = Path("server.py").read_text(encoding="utf-8")
        self.assertIn('request.method == "OPTIONS"', source)
        self.assertIn("app.make_default_options_response()", source)
        self.assertIn("valid_api_token(api_token, supplied)", source)
        self.assertIn("not is_loopback_bind(bind_host) and not api_token", source)
        self.assertIn("safe_mutation_origin(origin, request.host_url", source)
        self.assertIn("len(api_token) < 32", source)
        main = source[source.index('if __name__ == "__main__":'):]
        self.assertLess(main.index("len(api_token) < 32"),main.index("serve(bind_host,bind_port)"))
        self.assertIn("_web_workers.start()", source)

    def test_manifest_rejects_traversal_duplicate_and_bad_digest(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "item.txt").write_text("safe", encoding="utf-8")
            digest = hashlib.sha256(b"safe").hexdigest()
            manifest = root / "MANIFEST_SHA256.txt"

            manifest.write_text(f"{digest}  ../item.txt\n", encoding="utf-8")
            self.assertFalse(integrity_check.verify_manifest(root)["ok"])

            manifest.write_text(
                f"{digest}  item.txt\n{digest}  item.txt\n", encoding="utf-8"
            )
            self.assertFalse(integrity_check.verify_manifest(root)["ok"])

            manifest.write_text("not-a-digest  item.txt\n", encoding="utf-8")
            self.assertFalse(integrity_check.verify_manifest(root)["ok"])

    def test_runtime_json_rejects_nan(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "latest_bad.json"
            path.write_text('{"value": NaN}', encoding="utf-8")
            result = integrity_check.verify_runtime_json(td)
        self.assertFalse(result["ok"])
        self.assertIn("non-standard JSON", result["failures"][0])

    def test_multiple_logger_instances_keep_one_chain(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "audit.jsonl"
            loggers = [audit_log.AuditLogger(path) for _ in range(4)]
            threads = [
                threading.Thread(
                    target=loggers[index % len(loggers)].write,
                    args=("test", {"index": index}),
                )
                for index in range(40)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            result = audit_log.AuditLogger(path).verify_chain()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["checked"], 40)

    def test_legacy_audit_rows_only_allowed_before_chain(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "audit.jsonl"
            path.write_text(json.dumps({"legacy": True}) + "\n", encoding="utf-8")
            logger = audit_log.AuditLogger(path)
            logger.write("new", {"value": 1})
            valid = logger.verify_chain()
            self.assertTrue(valid["ok"], valid)
            self.assertEqual(valid["legacy"], 1)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({"late_legacy": True}) + "\n")
            invalid = logger.verify_chain()
        self.assertFalse(invalid["ok"])

    def test_clear_backup_is_timestamped_and_not_overwritten(self):
        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td)
            db_path = data_dir / "scanner.db"
            with patch.object(database, "DATA_DIR", data_dir), patch.object(
                database, "DB_PATH", db_path
            ):
                database.init_db()
                first = database.export_to_json(backup=True)
                second = database.export_to_json(backup=True)
        self.assertNotEqual(first["directory"], second["directory"])
        self.assertTrue(first["backup"])
        self.assertTrue(second["backup"])


if __name__ == "__main__":
    unittest.main()