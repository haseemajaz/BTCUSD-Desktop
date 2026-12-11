"""Round 94 Bundle A: backup completeness + visibility freshness."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import state_bundle
import support_bundle
from alert_visibility import append_delivery_entry, read_delivery_log
from audit_log import AuditLogger

ENGINE = Path(__file__).resolve().parent.parent


def entry():
    return {"time_utc": "2026-12-11T10:00:00+00:00", "kind": "alert",
            "outcome": "delivered", "http_status": 204}


class BackupCompletenessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.engine = root / "engine"
        self.data = self.engine / "data"
        self.runtime = root / ".runtime"
        self.data.mkdir(parents=True)
        self.runtime.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_new_stores(self):
        append_delivery_entry(self.data / "webhook_deliveries.jsonl", entry())
        (self.engine / "backtest_run_history.json").write_text(
            json.dumps([{"run_id": "abc"}]), encoding="utf-8")

    def test_state_bundle_includes_round93_stores_and_restores(self):
        self._seed_new_stores()
        bundle = Path(self.tmp.name) / "bundle.zip"
        manifest = state_bundle.export_bundle(
            bundle, data_dir=self.data, runtime_dir=self.runtime)
        names = [e["name"] for e in manifest["entries"]]
        self.assertIn("webhook_deliveries.jsonl", names)
        self.assertIn("backtest_run_history.json", names)
        self.assertTrue(state_bundle.verify_bundle(bundle)["ok"])
        # Restore into fresh locations.
        engine2 = Path(self.tmp.name) / "engine2"
        data2 = engine2 / "data"
        runtime2 = Path(self.tmp.name) / "runtime2"
        result = state_bundle.import_bundle(
            bundle, data_dir=data2, runtime_dir=runtime2)
        self.assertIn("webhook_deliveries.jsonl", result["imported"])
        self.assertIn("backtest_run_history.json", result["imported"])
        self.assertTrue((data2 / "webhook_deliveries.jsonl").is_file())
        self.assertTrue((engine2 / "backtest_run_history.json").is_file())

    def test_old_bundle_without_new_stores_still_imports(self):
        # Hand-build a pre-Round-94 bundle: only the audit log entry.
        payload = b'{"event_type":"legacy"}\n'
        import hashlib
        manifest = {"format": 1, "created_utc": "2026-12-10T00:00:00+00:00",
                    "app_version": "3.9.102-btc", "build": "Round93",
                    "entries": [{"name": "audit_events.jsonl", "kind": "file",
                                 "sha256": hashlib.sha256(payload).hexdigest(),
                                 "bytes": len(payload)}]}
        bundle = Path(self.tmp.name) / "old.zip"
        with zipfile.ZipFile(bundle, "w") as zf:
            zf.writestr("audit_events.jsonl", payload)
            zf.writestr(state_bundle.MANIFEST_NAME, json.dumps(manifest))
        result = state_bundle.import_bundle(
            bundle, data_dir=self.data, runtime_dir=self.runtime)
        self.assertEqual(result["imported"], ["audit_events.jsonl"])

    def test_support_bundle_inventories_new_stores_without_contents(self):
        self._seed_new_stores()
        dest = Path(self.tmp.name) / "support.zip"
        summary = support_bundle.create_support_bundle(
            dest, engine_dir=self.engine, runtime_dir=self.runtime,
            logs_dir=Path(self.tmp.name) / "logs")
        inventory = {row["name"]: row
                     for row in summary["diagnostics"]["state_inventory"]}
        self.assertTrue(inventory["webhook_deliveries.jsonl"]["present"])
        self.assertTrue(inventory["backtest_run_history.json"]["present"])
        with zipfile.ZipFile(dest) as zf:
            names = zf.namelist()
            blob = b"".join(zf.read(n) for n in names)
        self.assertNotIn("webhook_deliveries.jsonl", names)
        self.assertNotIn("backtest_run_history.json", names)
        self.assertNotIn(b'"run_id"', blob)


class AuditVerificationCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "audit_events.jsonl"
        AuditLogger._verified_cache.clear()

    def tearDown(self):
        AuditLogger._verified_cache.clear()
        self.tmp.cleanup()

    def test_unchanged_file_serves_verified_snapshot(self):
        AuditLogger(self.path).write("signal_decision", {"pattern": "A"})
        rows = AuditLogger(self.path).load_verified()
        self.assertEqual(len(rows), 1)
        with patch.object(AuditLogger, "_verify_lines",
                          side_effect=AssertionError("re-verified")):
            again = AuditLogger(self.path).load_verified()
        self.assertEqual(again, rows)
        # Mutating the returned copy must not poison the cache.
        again[0]["pattern"] = "tampered"
        self.assertEqual(
            AuditLogger(self.path).load_verified()[0]["pattern"], "A")

    def test_any_change_reverifies_and_corruption_still_fails(self):
        AuditLogger(self.path).write("signal_decision", {"pattern": "A"})
        AuditLogger(self.path).load_verified()
        AuditLogger(self.path).write("signal_decision", {"pattern": "B"})
        rows = AuditLogger(self.path).load_verified()
        self.assertEqual([r["pattern"] for r in rows], ["A", "B"])
        text = self.path.read_text(encoding="utf-8")
        self.path.write_text(text.replace('"B"', '"C"'), encoding="utf-8")
        with self.assertRaises(ValueError):
            AuditLogger(self.path).load_verified()
        # Corrupt result is not cached: restoring verifies again.
        self.path.write_text(text, encoding="utf-8")
        self.assertEqual(len(AuditLogger(self.path).load_verified()), 2)


class DeliveryAppendBoundTests(unittest.TestCase):
    def test_append_onto_oversized_tampered_file_self_heals_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "webhook_deliveries.jsonl"
            line = json.dumps(entry()) + "\n"
            path.write_text(line * 20000, encoding="utf-8")
            append_delivery_entry(path, entry())
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertLessEqual(len(lines), 200)
            data = read_delivery_log(path, limit=200)
            self.assertEqual(len(data["entries"]), 200)


class PanelPollingTests(unittest.TestCase):
    def test_workspace_alert_panel_polls_visibility_aware(self):
        text = (ENGINE / "workspace.html").read_text(encoding="utf-8")
        self.assertIn("setInterval(loadAlertVisibility, 5000)", text)
        self.assertIn("alertVisibilityBusy", text)
        self.assertIn('document.visibilityState === "hidden"', text)


if __name__ == "__main__":
    unittest.main()
