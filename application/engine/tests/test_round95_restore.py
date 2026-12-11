"""Round 95 Bundle A: restore honesty.

Deleted setup/tag restored from prefs drops + reloads immediately,
reversed persisted date pair dropped on restore, equity prefs
persist only on user range change, and state-bundle verify derives
entry kind from the artifact table instead of trusting the manifest.
"""
import hashlib
import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

import state_bundle

ENGINE = Path(__file__).resolve().parent.parent


def read(name):
    return (ENGINE / name).read_text(encoding="utf-8")


class WorkspaceRestoreTests(unittest.TestCase):
    def test_deleted_setup_or_tag_drops_and_reloads_immediately(self):
        text = read("workspace.html")
        self.assertIn("droppedStaleFilter", text)
        self.assertIn("!data.setups.includes(current)", text)
        self.assertIn("!data.tags.includes(currentTag)", text)
        # The drop reloads now, not on the next 5s poll, and the
        # cleaned value is what gets persisted.
        drop_block = text.split("if (droppedStaleFilter) {", 1)[1][:200]
        self.assertIn("persistJournalFilters();", drop_block)
        self.assertIn("loadHistory(0);", drop_block)

    def test_reversed_date_pair_dropped_on_restore(self):
        text = read("workspace.html")
        self.assertIn("fromDate > toDate", text)
        block = text.split("fromDate > toDate", 1)[1][:300]
        self.assertIn('$("journalFrom").value = "";', block)
        self.assertIn('$("journalTo").value = "";', block)


class DashboardPersistTests(unittest.TestCase):
    def test_equity_persist_only_on_user_range_change(self):
        text = read("dashboard.html")
        body = text.split("async function paperEqLoad(range, btn){", 1)[1]
        body = body[:600]
        self.assertIn("if(btn) persistDashboardPrefs();", body)
        # Poll + initial load call without a button: no prefs write.
        self.assertIn("setInterval(()=>paperEqLoad(paperEqRange),60000)",
                      text)
        # Range buttons still pass themselves (user action persists).
        self.assertIn("onclick=\"paperEqLoad('week',this)\"", text)


class BundleKindTests(unittest.TestCase):
    def _bundle(self, tmp, entries):
        path = Path(tmp) / "bundle.zip"
        manifest_entries = []
        with zipfile.ZipFile(path, "w") as zf:
            for name, kind, data in entries:
                zf.writestr(name, data)
                manifest_entries.append({
                    "name": name, "kind": kind,
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "bytes": len(data)})
            zf.writestr(state_bundle.MANIFEST_NAME, json.dumps({
                "format": state_bundle.FORMAT,
                "entries": manifest_entries}))
        return path

    def test_relabelled_sqlite_still_quick_checked(self):
        # scanner.db labelled "file" in the manifest with garbage
        # payload: kind is derived, so quick_check runs and fails.
        with tempfile.TemporaryDirectory() as tmp:
            path = self._bundle(tmp, [("scanner.db", "file",
                                       b"not a database")])
            result = state_bundle.verify_bundle(path)
        self.assertFalse(result["ok"])
        self.assertTrue(any("quick_check" in f
                            for f in result["failures"]))

    def test_relabelled_file_still_verifies_as_file(self):
        # The reverse relabel must not invent a quick_check either:
        # audit_events.jsonl is a file artifact whatever the
        # manifest claims.
        with tempfile.TemporaryDirectory() as tmp:
            path = self._bundle(
                tmp, [("audit_events.jsonl", "sqlite", b"{}\n")])
            result = state_bundle.verify_bundle(path)
        self.assertTrue(result["ok"], result["failures"])

    def test_unknown_entry_fails_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._bundle(tmp, [("mystery.bin", "file", b"x")])
            result = state_bundle.verify_bundle(path)
        self.assertFalse(result["ok"])
        self.assertTrue(any("unknown bundle entry" in f
                            for f in result["failures"]))

    def test_real_sqlite_and_anchor_kinds_derived(self):
        self.assertEqual(state_bundle._kind_for("scanner.db"), "sqlite")
        self.assertEqual(
            state_bundle._kind_for("demo-execution.sqlite3"), "sqlite")
        self.assertEqual(
            state_bundle._kind_for("webhook_deliveries.jsonl"), "file")
        self.assertEqual(
            state_bundle._kind_for("demo-risk-abc.json"), "file")
        self.assertEqual(
            state_bundle._kind_for("trading/demo-risk-abc.json"), "file")
        self.assertIsNone(state_bundle._kind_for("demo-risk-../x.json"))
        self.assertIsNone(state_bundle._kind_for("nope.db"))
        self.assertIsNone(state_bundle._kind_for(None))

    def test_valid_bundle_still_verifies(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "real.db"
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE t (x INTEGER)")
            conn.commit()
            conn.close()
            path = self._bundle(tmp, [
                ("scanner.db", "sqlite", db_path.read_bytes()),
                ("demo-risk-k.json", "file", b"{}")])
            result = state_bundle.verify_bundle(path)
        self.assertTrue(result["ok"], result["failures"])
        self.assertEqual(result["checked"], 2)


if __name__ == "__main__":
    unittest.main()
