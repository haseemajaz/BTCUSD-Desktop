"""Round 77 Bundle 4 (One Backtest) regression tests.

Pins: workspace's adoption of the shared publication guard (incl. the
quote_age_seconds check its private copy lacked), the byte-identical
backtest helpers living in one shared served file, and backtest
provenance — a data fingerprint from both writers, surfaced by the
results API.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

ENGINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(ENGINE / "tests"))

import server  # noqa: E402
import backtest  # noqa: E402


def _extract(text, name):
    m = re.search(r"^(\s*)function " + re.escape(name) + r"\(", text, re.M)
    assert m, name
    tail = text[m.start():]
    end = re.search(r"^" + re.escape(m.group(1)) + r"}", tail, re.M)
    return tail[:end.end()]


class WorkspaceGuardTests(unittest.TestCase):
    def test_workspace_loads_and_uses_shared_guard(self):
        text = (ENGINE / "workspace.html").read_text(encoding="utf-8")
        self.assertIn('<script src="/publication-guard.js"></script>', text)
        self.assertIn("PublicationGuard.gate(serverState)", text)
        self.assertIn("PublicationGuard.mark(data, started)", text)

    @unittest.skipUnless(shutil.which("node"), "Node required")
    def test_is_current_applies_the_shared_gate(self):
        workspace = (ENGINE / "workspace.html").read_text(encoding="utf-8")
        guard = (ENGINE / "publication_guard.js").read_text(encoding="utf-8")
        script = guard + """
const PublicationGuard = module.exports;
let serverState=null, display=null, receipt=performance.now(), offline=false;
const num=(v)=>typeof v==="number"&&Number.isFinite(v);
""" + _extract(workspace, "workspaceUnverified") + "\n" + _extract(workspace, "isCurrent") + """
const assert=require('node:assert/strict');
const now=new Date().toISOString();
function base(){return {display_only:false, ready:true,
  publication_gate:{ready:true, age_seconds:0, quote_age_seconds:0}};}
display={quote_time_utc:now};
// Complete gate -> current.
serverState=PublicationGuard.mark(base(), performance.now());
assert.equal(isCurrent(), true);
// The audit's gap: a gate without quote_age_seconds used to pass
// workspace's private copy; the shared gate fails closed.
const noQuote=base(); delete noQuote.publication_gate.quote_age_seconds;
serverState=PublicationGuard.mark(noQuote, performance.now());
assert.equal(isCurrent(), false);
// A cached previous analysis is not current.
const cached=base(); cached.cached_previous_analysis=true;
serverState=PublicationGuard.mark(cached, performance.now());
assert.equal(isCurrent(), false);
console.log('ok');
"""
        result = subprocess.run(["node", "-e", script],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)


class SharedHelpersTests(unittest.TestCase):
    def test_shared_file_served_and_pages_load_it(self):
        with server.app.test_client() as client:
            resp = client.get("/backtest-shared.js")
            self.assertEqual(resp.status_code, 200)
            self.assertIn("function btEscape(", resp.get_data(as_text=True))
        for page in ("dashboard.html", "backtest.html"):
            text = (ENGINE / page).read_text(encoding="utf-8")
            self.assertIn('<script src="/backtest-shared.js"></script>', text)
            self.assertNotIn("function btEscape(", text)
            self.assertNotIn("function btPointwiseMedian(", text)
            self.assertNotIn("function mcPointwiseMedian(", text)


class FingerprintTests(unittest.TestCase):
    def _frame(self, closes):
        import pandas as pd
        idx = pd.date_range("2026-01-01", periods=len(closes), freq="5min", tz="UTC")
        return pd.DataFrame({"open": closes, "high": [c + 1 for c in closes],
                             "low": [c - 1 for c in closes], "close": closes},
                            index=idx)

    def test_fingerprint_stable_and_sensitive(self):
        a = backtest.data_fingerprint({"M5": self._frame([100.0, 101.0, 102.0])})
        b = backtest.data_fingerprint({"M5": self._frame([100.0, 101.0, 102.0])})
        c = backtest.data_fingerprint({"M5": self._frame([100.0, 101.0, 103.0])})
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertEqual(len(a), 64)

    def test_legacy_writer_stamps_provenance(self):
        from test_v3_9_16_legacy_export import frame, trade
        with tempfile.TemporaryDirectory() as td:
            feed = NS(symbol="BTCUSDm", connect=Mock(return_value=True),
                      disconnect=Mock(),
                      get_ohlcv=Mock(side_effect=lambda tf, **kw: frame()),
                      get_tick=Mock(return_value={"bid": 100.0, "ask": 101.0}))
            with patch.object(backtest, "MT5_AVAILABLE", True), \
                    patch.object(backtest, "MT5Feed", return_value=feed, create=True), \
                    patch.object(backtest, "Backtester",
                                 return_value=NS(run=Mock(return_value=[trade()]))), \
                    patch.object(backtest, "RESULTS_FILE", Path(td) / "legacy.json"):
                results = backtest.run_backtest(timeframes=["H1"], bars=250)
            self.assertEqual(results["engine"]["name"], "legacy")
            self.assertEqual(len(results["engine"]["data_fingerprint"]), 64)
            # And the results API surfaces it as provenance.
            saved = dict(server.bt_state)
            try:
                server.bt_state.update(results=results, step="done",
                                       error="", running=False)
                with server.app.test_client() as client:
                    payload = client.get("/api/backtest/results").get_json()
                self.assertEqual(payload["provenance"]["engine"], "legacy")
                self.assertEqual(payload["provenance"]["data_fingerprint"],
                                 results["engine"]["data_fingerprint"])
                self.assertIn("summary_consistency", payload)
            finally:
                server.bt_state.clear()
                server.bt_state.update(saved)


if __name__ == "__main__":
    unittest.main()
