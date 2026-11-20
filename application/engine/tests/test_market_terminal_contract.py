import re
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


class MarketTerminalContractTests(unittest.TestCase):
    def test_server_exposes_btcusd_terminal_and_deep_candle_api(self):
        source=(ROOT/'server.py').read_text(encoding='utf-8')
        self.assertIn('@app.route("/terminal")',source)
        self.assertIn('@app.route("/api/terminal/candles")',source)
        self.assertIn('closed_candles_only',source)
        self.assertIn('terminal_signatures',source)

    def test_terminal_has_broad_charting_controls(self):
        html=(ROOT/'market_terminal.html').read_text(encoding='utf-8')
        for text in (
            'BTCUSD CHART STUDIO','Indicators','Bollinger Bands','Session VWAP',
            'RSI 14','MACD','Fibonacci retracement','Price Alert','Replay',
            'Upcoming BTCUSD opportunities','exportPNG','saveWorkspace',
        ):
            self.assertIn(text,html)
        self.assertNotRegex(html,re.compile(r'XAU|GOLD/USD',re.I))

    def test_terminal_precomputes_indicators_from_full_history(self):
        html=(ROOT/'market_terminal.html').read_text(encoding='utf-8')
        for text in (
            'function buildSeries()',
            'ema200:ema(cl,200)',
            'function viewWindow()',
            "ss=k=>(C.series[k]||[]).slice(vw.start,vw.end)",
        ):
            self.assertIn(text,html)

    def test_terminal_preserves_workspace_during_background_refresh(self):
        html=(ROOT/'market_terminal.html').read_text(encoding='utf-8')
        for text in (
            'async function safeJson',
            'loadTF(C.tf,false)',
            'requestAnimationFrame',
            't:q.t',
        ):
            self.assertIn(text,html)

    def test_terminal_blocks_replay_lookahead_and_stale_requests(self):
        html=(ROOT/'market_terminal.html').read_text(encoding='utf-8')
        for text in (
            'Current radar hidden during historical replay',
            'Current delivery zones hidden during historical replay',
            'if(C.replay)return;',
            'const seq=++C.loadSeq',
            'new AbortController()',
            'if(seq!==C.loadSeq)return',
            "cache:'no-store'",
        ):
            self.assertIn(text,html)

    def test_terminal_recovers_from_corrupt_local_storage(self):
        html=(ROOT/'market_terminal.html').read_text(encoding='utf-8')
        for text in (
            'function readLocalJSON',
            "function readStored",
            "function writeStored",
            "without deleting the saved data",
            "C.drawings.slice(-500)",
            "validTF=['M1','M5','M15','M30','H1','H4','D1','W1']",
        ):
            self.assertIn(text,html)

        self.assertNotIn("localStorage.removeItem(",html)

    def test_frontends_avoid_poll_overlap_and_reject_cross_timeframe_fallback(self):
        terminal=(ROOT/'market_terminal.html').read_text(encoding='utf-8')
        dashboard=(ROOT/'dashboard.html').read_text(encoding='utf-8')
        radar=(ROOT/'radar.html').read_text(encoding='utf-8')
        # v3.9.73: the old unconditional fallback relabelled M15 rows as H4.
        # Keep poll-overlap checks, but require explicit timeframe provenance.
        self.assertNotIn('incoming=fresh||C.all',terminal)
        self.assertIn('bars.timeframe===tf&&PublicationGuard.candles(bars.candles)',terminal)
        self.assertIn('if(changing){C.all=[];C.series={}',terminal)
        self.assertIn('Cached ${C.tf} bars · analysis unavailable',terminal)
        self.assertIn('stateFetchBusy',dashboard)
        self.assertIn('refreshBusy',radar)
        self.assertIn('document.visibilityState==="hidden"',dashboard)
        self.assertIn('document.visibilityState==="hidden"',radar)

    def test_server_defaults_to_local_only_and_bounds_queries(self):
        source=(ROOT/'server.py').read_text(encoding='utf-8')
        self.assertIn('BTCUSD_BIND_HOST", "127.0.0.1"',source)
        self.assertIn('get_recent_signals(limit,tf)',source)
        self.assertIn('if not 1<=limit<=1000:',source)
        self.assertIn('len(request.args.getlist(name))>1',source)
        self.assertIn('"Cache-Control"] = "no-store, max-age=0"',source)
        self.assertIn('DELETE BTCUSD RESEARCH DATA',source)
        self.assertNotIn('"Access-Control-Allow-Origin"]  = "*"',source)

    def test_all_user_launchers_are_btcusd_named(self):
        for name in ('OPEN_BTCUSD_CHART_STUDIO.bat',
                     'OPEN_BTCUSD_CHART_STUDIO_DESKTOP.bat',
                     'START_BTCUSD_PLATFORM.bat'):
            # v3.9.88: preserve checks against intentionally archived launchers.
            text=(ROOT.parents[1]/'documentation'/'legacy-launchers'/(name+'.txt')).read_text(encoding='utf-8')
            self.assertIn('BTCUSD',text)


if __name__=='__main__':
    unittest.main()
