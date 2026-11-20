import json
import math
import tempfile
import unittest
from pathlib import Path

from runtime_utils import atomic_json_write, calculate_position_size


class RuntimeHardeningTests(unittest.TestCase):
    def test_position_size_rejects_non_finite_and_excessive_risk(self):
        result, status = calculate_position_size(
            10000, math.nan, 100000, 99000, 0.01, 0.01, 0.01, 10, 0.01
        )
        self.assertEqual(status, 400)
        self.assertIn("finite", result["error"])
        result, status = calculate_position_size(
            10000, 11, 100000, 99000, 0.01, 0.01, 0.01, 10, 0.01
        )
        self.assertEqual(status, 400)
        self.assertIn("risk_pct", result["error"])

    def test_position_size_never_exceeds_risk_budget(self):
        result, status = calculate_position_size(
            10000, 1, 100000, 99500, 0.01, 0.01, 0.01, 100, 0.01
        )
        self.assertEqual(status, 200)
        self.assertLessEqual(result["risk_actual"], result["risk_usd"])

    def test_atomic_writer_rejects_nan_without_corrupting_previous_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "result.json"
            path.write_text('{"stable": true}', encoding="utf-8")
            with self.assertRaises(ValueError):
                atomic_json_write(path, {"bad": math.nan})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"stable": True})

    def test_server_uses_module_relative_paths(self):
        source = Path("server.py").read_text(encoding="utf-8")
        self.assertIn('BASE_DIR = Path(__file__).resolve().parent', source)
        self.assertIn('BASE_DIR / "dashboard.html"', source)
        self.assertIn('DATA_DIR / "latest_radar.json"', source)

    def test_cross_origin_browser_mutation_is_rejected(self):
        source = Path("server.py").read_text(encoding="utf-8")
        self.assertIn("def protect_mutating_api", source)
        self.assertIn('"Cross-origin mutation rejected"', source)

    def test_database_clear_backs_up_and_clears_every_research_table(self):
        import inspect,database
        source=inspect.getsource(database.backup_and_clear)
        self.assertLess(source.index("BEGIN IMMEDIATE"),source.index("backup=_create_backup(conn)"))
        self.assertLess(source.index("backup=_create_backup(conn)"),source.index("verify_export_snapshot"))
        self.assertLess(source.index("verify_export_snapshot"),source.index("for table in ('setups','all_signals','price_ticks')"))
        self.assertIn("conn.rollback()",inspect.getsource(database._owned_connection))
        self.assertIn("backup_and_clear()",Path("server.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()