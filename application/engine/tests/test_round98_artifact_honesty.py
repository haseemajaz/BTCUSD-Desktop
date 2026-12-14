"""Round 98 Bundle A: artifact-honesty completions.

A1 — engine manifest excludes generated state (the ZIP builder
already excluded it; the manifest promised two files the ZIP
never contains, so verification from a fresh extraction failed).
A2 — dashboard alert log DOM trimmed with its array (the 80-row
cap and dedupe covered the array only; the DOM grew past 80 and
duplicated evicted pairs on re-fire).
A3 — sampling bound corrected to 1,001 (dashboard comment +
tightened test bound; live caption already used actual values).
"""
import importlib.util
import tempfile
import unittest
from pathlib import Path

from node_harness import extract_function, run_node

ENGINE = Path(__file__).resolve().parent.parent
ROOT = ENGINE.parent.parent


def _builder():
    spec = importlib.util.spec_from_file_location(
        "build_release_r98", ROOT / "scripts" / "build_release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class EngineManifestExclusionTests(unittest.TestCase):
    def test_regenerated_manifest_excludes_generated_state(self):
        builder = _builder()
        with tempfile.TemporaryDirectory() as td:
            engine = Path(td) / "engine"
            engine.mkdir()
            (engine / "server.py").write_text("x", encoding="utf-8")
            # Generated state that exists in-tree at build time.
            (engine / "backtest_run_history.json").write_text(
                "{}", encoding="utf-8")
            (engine / "backtest_run_history.json.lock").write_text(
                "", encoding="utf-8")
            (engine / "paper.db").write_bytes(b"")
            (engine / "webhook_deliveries.jsonl").write_text(
                "", encoding="utf-8")
            (engine / "last-good-workspace.json").write_text(
                "{}", encoding="utf-8")
            (engine / "logs").mkdir()
            (engine / "logs" / "app.log").write_text("x", encoding="utf-8")
            (engine / "data").mkdir()
            (engine / "data" / "ticks.csv").write_text("x", encoding="utf-8")
            real_engine = builder.ENGINE
            builder.ENGINE = engine
            try:
                count = builder.regenerate_engine_manifest()
            finally:
                builder.ENGINE = real_engine
            manifest = (engine / "MANIFEST_SHA256.txt").read_text(
                encoding="utf-8")
            self.assertEqual(count, 1)
            self.assertIn("server.py", manifest)
            for bad in ("backtest_run_history.json", "paper.db",
                        "webhook_deliveries.jsonl",
                        "last-good-workspace.json", "logs/app.log",
                        "data/ticks.csv"):
                self.assertNotIn(bad, manifest)
            self.assertNotIn(".lock", manifest)

    def test_manifest_and_zip_exclusions_agree(self):
        # The point of the fix: one predicate decides both, so the
        # manifest can never again promise a file the ZIP drops.
        builder = _builder()
        for name in ("backtest_run_history.json",
                     "backtest_run_history.json.lock", "paper.db",
                     "webhook_deliveries.jsonl"):
            rel = Path("application") / "engine" / name
            self.assertTrue(builder._is_generated_state(rel), name)


class AlertLogTrimTests(unittest.TestCase):
    def test_dom_trimmed_with_array_and_no_duplicates(self):
        text = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        script = (
            "const G={aLog:[]};\n"
            "const rows=[];\n"
            "const log={children:rows,querySelector:()=>null,\n"
            "insertBefore:(it)=>{rows.unshift(it);},\n"
            "removeChild:(it)=>{const i=rows.indexOf(it);"
            "if(i>=0)rows.splice(i,1);}};\n"
            "Object.defineProperty(log,'lastChild',"
            "{get:()=>rows[rows.length-1]});\n"
            "const document={getElementById:()=>log,"
            "createElement:()=>({})};\n"
            "const clickS=()=>{};\n"
            "function sig(i){return {name:'P'+i,timeframe:'M5',"
            "direction:'BULLISH',signal:'BUY',entry:1,sl:2,tp:3,"
            "confidence:9,rr:2,timestamp:'t'};}\n"
            "function distinct(){return new Set("
            "rows.map(r=>r.innerHTML)).size;}\n"
            + extract_function(text, "addLog") + "\n"
            "for(let i=0;i<100;i++)addLog(sig(i));\n"
            "console.log(G.aLog.length+' '+rows.length+' '+distinct());\n"
            "for(let i=0;i<10;i++)addLog(sig(i));\n"
            "console.log(G.aLog.length+' '+rows.length+' '+distinct());\n"
            "addLog(sig(99));\n"
            "console.log(G.aLog.length+' '+rows.length+' '+distinct());\n"
        )
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.strip().splitlines()
        # 100 distinct -> array 80, DOM 80, all distinct.
        self.assertEqual(lines[0], "80 80 80")
        # Re-fire of the 10 evicted pairs -> no growth, no duplicates.
        self.assertEqual(lines[1], "80 80 80")
        # Re-fire of a pair still in the array -> no-op.
        self.assertEqual(lines[2], "80 80 80")

    def test_trim_uses_the_same_bound(self):
        text = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        fn = extract_function(text, "addLog")
        self.assertIn("G.aLog.length>80", fn)
        self.assertIn("log.children.length>80", fn)
        self.assertIn("log.removeChild(log.lastChild)", fn)


class SamplingBoundTests(unittest.TestCase):
    def test_dashboard_comment_states_true_bound(self):
        text = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn("samples to <=1,001 points", text)
        self.assertNotIn("1,005", text)

    def test_sampling_test_pins_true_bound(self):
        text = (ENGINE / "tests" / "test_round93_journal_equity.py"
                ).read_text(encoding="utf-8")
        self.assertIn("assertLessEqual(len(equities), 1001)", text)
        self.assertNotIn("1005", text)


if __name__ == "__main__":
    unittest.main()
