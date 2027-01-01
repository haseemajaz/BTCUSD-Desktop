"""Round 127 Bundles A + B: dependency currency + carried Infos.

Bundle A — numpy 2.5.5 -> 2.6.0, flask-cors 6.0.5 -> 6.1.0
(security release, CVE-2026-160572), coverage 7.18.0 -> 7.18.1.
The pins are asserted by the Round 77/92 pin tests (updated
with the bumps); the full suite under the new pins is the gate.
No new test file for A beyond those assertions.

Bundle B — the eighteen carried Infos ride along; sixteen with
a specified fix, each with a regression test here. Two have no
fix proposed and are left as recorded: Round 117 P2 (history-
load 503 note doubling) and Round 123 P2f (whitespace-joined
timeframe entry). Fixes, in audit order:

B1  Round 114 P2 + Round 125 P2k — out-of-range history metrics
    clamped to None in _clean_stored (one fix covers both).
B2  Round 115 P2 — equity empty-points branch resets the canvas
    aria-label (node test).
B3  Round 119 P2 — bps rejection reason uses four decimals.
B4  Round 120 P2 — CRLF journal notes normalised to LF.
B5  Round 122 P2a — DEL / C1 controls refused in journal notes.
B6  Round 122 P2b — minimal radar-packet shape per arm in the
    `all` computation (node test).
B7  Round 122 P2c — alignment_pct range-checked in the matrix
    coverage line (node test).
B8  Round 123 P2d — alignment_pct range-checked in both bias
    lines (node test).
B9  Round 123 P2e — smc trend / ma bias validated against
    their enums (node test). The enums are the engine's own:
    smc trends BULLISH/BEARISH/TRANSITION/INSUFFICIENT, mtf
    biases BULLISH/BEARISH/MIXED, ma per-frame bias
    BULLISH/BEARISH/NEUTRAL — a literal BULLISH/BEARISH/WAIT
    check would mislabel genuine engine output as WAIT.
B10 Round 124 P2g — non-list requested_timeframes dropped to
    None at load.
B11 Round 124 P2h — control characters refused in a journal
    tag part before the whitespace collapse.
B12 Round 124 P2i — non-object FVG skipped in renderZones
    (node test).
B13 Round 124 P2j — FVG type validated against BULLISH/
    BEARISH in renderZones (node test).
B14 Round 125 P2l — unparseable opened stamps excluded from
    date-filtered views.
B15 Round 127 P2m — webhook loopback check compares addresses
    (ipaddress.is_loopback, including IPv4-mapped forms), not
    strings. Note: is_loopback alone is False for
    ::ffff:127.0.0.1, so the mapped IPv4 address is checked too.
"""
import re
import tempfile
import unittest
from pathlib import Path

from backtest_history import _clean_stored
from journal_insights import filter_trades, normalize_tags, validate_note
from node_harness import extract_function, run_node
from risk_manager import RiskConfig, RiskManager
from test_risk_manager import SPEC, pattern
from webhook_alerts import validate_webhook_url

ENGINE = Path(__file__).resolve().parent.parent


def _stored_run(metrics=None, params=None):
    """A stored summary shaped like a hand-edited history file."""
    return {
        "metrics": metrics or {},
        "params": params or {},
        "recorded_utc": "2026-12-31T00:00:00+00:00",
        "generated_utc": "2026-12-31T00:00:00+00:00",
        "engine": "test",
        "data_fingerprint": "abc",
    }


class HistoryMetricClampTests(unittest.TestCase):
    """B1 — Round 114 P2 + Round 125 P2k, one clamp fix."""

    def test_out_of_range_metrics_clamp_to_none(self):
        clean = _clean_stored(_stored_run(metrics={
            "total_trades": -3, "wins": 5.5, "losses": -1,
            "win_rate": 1.5, "profit_factor": -1,
            "average_holding_bars": -3, "total_r": 2.5,
            "max_drawdown_r": -5.0, "adequate_sample": True,
        }))
        self.assertIsNotNone(clean)
        metrics = clean["metrics"]
        self.assertIsNone(metrics["total_trades"])
        self.assertIsNone(metrics["wins"])
        self.assertIsNone(metrics["losses"])
        self.assertIsNone(metrics["win_rate"])
        self.assertIsNone(metrics["profit_factor"])
        self.assertIsNone(metrics["average_holding_bars"])
        # Unranged fields are untouched.
        self.assertEqual(metrics["total_r"], 2.5)
        # Drawdown is equity_r - peak, so negative is the
        # convention and is NOT part of the clamp.
        self.assertEqual(metrics["max_drawdown_r"], -5.0)
        self.assertTrue(metrics["adequate_sample"])

    def test_negative_win_rate_clamps_to_none(self):
        clean = _clean_stored(_stored_run(metrics={"win_rate": -0.2}))
        self.assertIsNone(clean["metrics"]["win_rate"])

    def test_valid_metrics_survive(self):
        clean = _clean_stored(_stored_run(metrics={
            "total_trades": 10, "wins": 6, "losses": 4,
            "win_rate": 0.6, "profit_factor": 1.5,
            "average_holding_bars": 12, "total_r": 3.0,
            "max_drawdown_r": -1.25,
        }))
        metrics = clean["metrics"]
        self.assertEqual(metrics["total_trades"], 10)
        self.assertEqual(metrics["wins"], 6)
        self.assertEqual(metrics["losses"], 4)
        self.assertEqual(metrics["win_rate"], 0.6)
        self.assertEqual(metrics["profit_factor"], 1.5)
        self.assertEqual(metrics["average_holding_bars"], 12)
        self.assertEqual(metrics["max_drawdown_r"], -1.25)

    def test_zero_metrics_survive(self):
        # Falsy-but-valid zeros (Round 127 audit §2) still load.
        clean = _clean_stored(_stored_run(metrics={
            "total_trades": 0, "wins": 0, "losses": 0,
            "win_rate": 0, "profit_factor": 0.0,
            "average_holding_bars": 0, "adequate_sample": False,
        }))
        metrics = clean["metrics"]
        self.assertEqual(metrics["total_trades"], 0)
        self.assertEqual(metrics["wins"], 0)
        self.assertEqual(metrics["win_rate"], 0)
        self.assertEqual(metrics["profit_factor"], 0.0)
        self.assertFalse(metrics["adequate_sample"])


class NonListParamsTests(unittest.TestCase):
    """B10 — Round 124 P2g."""

    def test_non_list_requested_timeframes_drops_to_none(self):
        for value in ("M5", 5, True, {"M5": True}):
            with self.subTest(value=value):
                clean = _clean_stored(_stored_run(params={
                    "requested_timeframes": value}))
                self.assertIsNone(
                    clean["params"]["requested_timeframes"])

    def test_list_requested_timeframes_survives(self):
        clean = _clean_stored(_stored_run(params={
            "requested_timeframes": ["M5", "M15"]}))
        self.assertEqual(clean["params"]["requested_timeframes"],
                         ["M5", "M15"])


class BpsReasonTests(unittest.TestCase):
    """B3 — Round 119 P2: four decimals on the actual spread."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / "risk_state.json"

    def test_bps_reason_shows_four_decimals(self):
        # spread 150.02 on entry 100000 is exactly 15.002 bps,
        # just over the 15 bps cap.
        rm = RiskManager(RiskConfig(
            risk_pct=0.5, max_spread_price=1e9, max_spread_bps=15.0),
            self.state)
        plan = rm.build_plan(pattern(), symbol="BTCUSD",
                             equity=10_000, spread=150.02,
                             symbol_spec=SPEC)
        self.assertFalse(plan.approved)
        self.assertIn("Spread 15.0020 bps exceeds maximum 15.00 bps",
                      plan.reason)


class JournalNoteControlTests(unittest.TestCase):
    """B4 — Round 120 P2; B5 — Round 122 P2a."""

    def test_crlf_note_normalised_to_lf(self):
        self.assertEqual(validate_note("line1\r\nline2"),
                         "line1\nline2")
        self.assertEqual(validate_note("a\r\nb\r\nc"), "a\nb\nc")

    def test_lone_cr_still_refused(self):
        with self.assertRaises(ValueError):
            validate_note("a\rb")

    def test_del_and_c1_refused(self):
        for note in ("a\x7fb", "a\x85b", "a\x9fb", "\x7f", "a\x80b"):
            with self.subTest(note=repr(note)):
                with self.assertRaises(ValueError):
                    validate_note(note)

    def test_allowed_controls_still_pass(self):
        self.assertEqual(validate_note("a\tb\nc"), "a\tb\nc")


class JournalTagControlTests(unittest.TestCase):
    """B11 — Round 124 P2h."""

    def test_control_in_tag_part_refused_before_collapse(self):
        for raw in ("a\x85b", "a\x0bb", "a\tb", "a\nb", "a\x0cb",
                    ["a\x7fb"], ["a\x9fb"]):
            with self.subTest(raw=repr(raw)):
                with self.assertRaises(ValueError):
                    normalize_tags(raw)

    def test_plain_tags_still_normalise(self):
        self.assertEqual(normalize_tags("Scalp, swing"),
                         ["scalp", "swing"])
        self.assertEqual(normalize_tags("  scalp  "), ["scalp"])


class DateFilterMalformedStampTests(unittest.TestCase):
    """B14 — Round 125 P2l."""

    def _trades(self):
        return [
            {"id": 1, "opened_utc": "garbage", "status": "WIN",
             "pattern": "A", "timeframe": "M5"},
            {"id": 2, "opened_utc": "2026-12-01T10:00:00+00:00",
             "status": "WIN", "pattern": "A", "timeframe": "M5"},
            {"id": 3, "opened_utc": "2026-12-05T10:00:00+00:00",
             "status": "LOSS", "pattern": "A", "timeframe": "M5"},
        ]

    def test_malformed_stamp_excluded_from_date_filtered_view(self):
        found = filter_trades(self._trades(), date_from="2026-12-01",
                              date_to="2026-12-31")
        self.assertEqual([t["id"] for t in found], [2, 3])

    def test_malformed_stamp_excluded_from_date_from_only(self):
        found = filter_trades(self._trades(), date_from="2026-12-01")
        self.assertEqual([t["id"] for t in found], [2, 3])

    def test_malformed_stamp_kept_without_date_filter(self):
        found = filter_trades(self._trades())
        self.assertEqual([t["id"] for t in found], [1, 2, 3])


class WebhookLoopbackTests(unittest.TestCase):
    """B15 — Round 127 P2m."""

    def test_expanded_ipv6_loopback_accepted(self):
        self.assertEqual(
            validate_webhook_url("http://[0:0:0:0:0:0:0:1]:8080/hook"),
            "http://[0:0:0:0:0:0:0:1]:8080/hook")

    def test_ipv4_mapped_loopback_accepted(self):
        self.assertEqual(
            validate_webhook_url("http://[::ffff:127.0.0.1]:8080/hook"),
            "http://[::ffff:127.0.0.1]:8080/hook")

    def test_canonical_loopback_still_accepted(self):
        for url in ("http://[::1]:8080/hook", "http://[::1]/hook",
                    "http://localhost:8080/hook",
                    "http://127.0.0.1:8080/hook"):
            with self.subTest(url=url):
                self.assertEqual(validate_webhook_url(url), url)

    def test_mapped_non_loopback_still_refused(self):
        with self.assertRaises(ValueError):
            validate_webhook_url("http://[::ffff:8.8.8.8]:8080/hook")

    def test_non_loopback_http_still_refused(self):
        with self.assertRaises(ValueError):
            validate_webhook_url("http://example.com/hook")


def _extract_async_function(text, name):
    """Brace-balanced extraction for `async function name(...)`."""
    m = re.search(r"^async function " + re.escape(name) + r"\(", text, re.M)
    if not m:
        raise AssertionError(f"async function {name} not found")
    i = text.index("{", m.start())
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[m.start():j + 1]
    raise AssertionError(f"unbalanced braces in {name}")


class EquityEmptyBranchNodeTests(unittest.TestCase):
    """B2 — Round 115 P2: empty-points branch resets the label."""

    def _run_paper_eq_load(self, payload):
        text = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        script = (
            "let paperEqRange='session';\n"
            "let paperEqChart=null;\n"
            "let liveCharts=0;\n"
            "class Chart{constructor(){liveCharts++;}destroy(){liveCharts--;}}\n"
            "globalThis.window={Chart};\n"
            "const PALETTE={grid:'#888',red:'#f00',green:'#0f0',"
            "chartUp:'#0f0',chartDown:'#f00',muted:'#888',purple:'#80f',"
            "blue:'#00f',amber:'#fa0'};\n"
            "function paletteRgba(c,a){return c;}\n"
            "function themeChartDefaults(){}\n"
            "function paperEqMarkerPlugin(d){return {id:'stub'};}\n"
            "let summaryText='',canvasAria='old label from previous draw';\n"
            "function makeEl(){return {classList:{toggle(){}},"
            "set textContent(v){summaryText=v;},"
            "get textContent(){return summaryText;},"
            "setAttribute(k,v){if(k==='aria-label')canvasAria=v;},"
            "getContext(){return {};}};}\n"
            "const els={};\n"
            "globalThis.document={getElementById(id){"
            "if(!els[id])els[id]=makeEl();return els[id];}};\n"
            "const payload=" + payload + ";\n"
            "globalThis.fetch=async()=>({ok:true,json:async()=>payload});\n"
            + extract_function(text, "paperEqValidate") + "\n"
            + extract_function(text, "paperEqMarkerNote") + "\n"
            + _extract_async_function(text, "paperEqLoad") + "\n"
            "(async()=>{\n"
            "  await paperEqLoad('session');\n"
            "  console.log(summaryText);\n"
            "  console.log(canvasAria);\n"
            "})();\n"
        )
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip().splitlines()

    def test_empty_points_resets_canvas_aria_label(self):
        payload = ("{points:[],latest:null,change_r:0.0,"
                   "max_drawdown_r:0.0,current_drawdown_r:0.0,"
                   "sampled_points:0,total_points:0,markers_total:0,"
                   "journal_markers:[],markers_future:0,"
                   "retention_truncated:false,"
                   "retention_oldest_utc:null,retention_cap:10000}")
        lines = self._run_paper_eq_load(payload)
        self.assertIn("No paper equity snapshots in this range yet",
                      lines[0])
        self.assertEqual(
            lines[1],
            "Paper-account equity curve unavailable: "
            "no snapshots in this range.")


class RadarGuardsNodeTests(unittest.TestCase):
    """B6/B7/B8/B9/B12/B13 — radar display guards (node)."""

    def _radar_script(self, body):
        text = (ENGINE / "radar.html").read_text(encoding="utf-8")
        script = (
            "const validNumber=n=>typeof n==='number'&&Number.isFinite(n);\n"
            "const numberLabel=(n,d=0)=>validNumber(n)?n.toFixed(d):'Unavailable';\n"
            "const money=n=>validNumber(n)&&n>0?'$'+n.toLocaleString(undefined,{maximumFractionDigits:2}):'Unavailable';\n"
            "const esc=s=>String(s??'').replace(/[&<>\"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',\"'\":'&#39;'}[c]));\n"
            "let DATA={radar:{},matrix:{},fib:{},smc:{},ma:{}};\n"
            "globalThis.PublicationGuard={packet:p=>!!(p&&typeof p==='object'&&typeof p.generated_utc==='string'),"
            "radarCandidates:p=>Array.isArray(p&&p.candidates)?p.candidates:null,"
            "oscillator:n=>typeof n==='number'&&Number.isFinite(n)&&n>=0&&n<=100?n:null};\n"
            "const els={};\n"
            "function makeEl(){return {textContent:'',innerHTML:'',"
            "style:{setProperty(){},width:'',background:''}};}\n"
            "globalThis.document={querySelector:function(s){"
            "if(!els[s])els[s]=makeEl();return els[s];}};\n"
            "const $=q=>document.querySelector(q);\n"
            + extract_function(text, "pctInRange") + "\n"
            + extract_function(text, "enumLabel") + "\n"
            + extract_function(text, "radarArmComplete") + "\n"
            + extract_function(text, "currentRadarPacket") + "\n"
            + extract_function(text, "checkedRadarCandidates") + "\n"
            + extract_function(text, "radarStatus") + "\n"
            + extract_function(text, "renderSMC") + "\n"
            + extract_function(text, "renderMomentum") + "\n"
            + extract_function(text, "renderZones") + "\n"
            "function renderCards(){}\n"
            "function renderHeat(){}\n"
            "function renderClusters(){}\n"
            "function verifiedClusters(){return [];}\n"
            + body
        )
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip().splitlines()

    def _packets(self, *, matrix=None, fib=None, smc=None, ma=None,
                 radar=None):
        stamp = "'2026-12-31T00:00:00+00:00'"
        base = ("{generated_utc:" + stamp + "}")
        return {
            "matrix": matrix if matrix is not None else base,
            "fib": fib if fib is not None else base,
            "smc": smc if smc is not None else base,
            "ma": ma if ma is not None else base,
            "radar": radar if radar is not None else
                     ("{generated_utc:" + stamp + ",candidates:[]}"),
        }

    def _status_lines(self, packets):
        body = (
            "DATA={radar:" + packets["radar"] + ","
            "matrix:" + packets["matrix"] + ","
            "fib:" + packets["fib"] + ","
            "smc:" + packets["smc"] + ","
            "ma:" + packets["ma"] + "};\n"
            "radarStatus();\n"
            "console.log(document.querySelector('#stamp').textContent);\n"
            "console.log(document.querySelector('#liveDot').style.background);\n"
            "console.log(document.querySelector('#coverage').textContent);\n"
        )
        return self._radar_script(body)

    def test_fieldless_packets_leave_stamp_unavailable(self):
        # B6: fresh packets with no fields — the old code said
        # "Updated ..." with a green dot.
        lines = self._status_lines(self._packets())
        self.assertEqual(
            lines[0],
            "Analysis unavailable or incomplete · cached evidence hidden")
        self.assertEqual(lines[1], "var(--amber)")

    def test_complete_packets_show_updated_stamp(self):
        packets = self._packets(
            matrix=("{generated_utc:'2026-12-31T00:00:00+00:00',"
                    "coverage_pct:80,alignment_pct:75,"
                    "consensus_bias:'BULLISH',consensus_score:1.5,"
                    "available_timeframes:['M5'],"
                    "required_timeframes:['M5']}"),
            fib=("{generated_utc:'2026-12-31T00:00:00+00:00',"
                 "timeframes:{M5:{}},summary:{open_fvgs:1}}"),
            smc=("{generated_utc:'2026-12-31T00:00:00+00:00',"
                 "timeframes:{M5:{}}}"),
            ma=("{generated_utc:'2026-12-31T00:00:00+00:00',"
                "timeframes:{M5:{}}}"))
        lines = self._status_lines(packets)
        self.assertTrue(lines[0].startswith("Updated "))
        self.assertEqual(lines[1], "var(--green)")

    def test_string_timeframes_packet_is_incomplete(self):
        # B6: timeframes as "boom" is not a minimal shape.
        packets = self._packets(
            matrix=("{generated_utc:'2026-12-31T00:00:00+00:00',"
                    "coverage_pct:80}"),
            fib=("{generated_utc:'2026-12-31T00:00:00+00:00',"
                 "timeframes:'boom'}"),
            smc=("{generated_utc:'2026-12-31T00:00:00+00:00',"
                 "timeframes:{M5:{}}}"),
            ma=("{generated_utc:'2026-12-31T00:00:00+00:00',"
                "timeframes:{M5:{}}}"))
        lines = self._status_lines(packets)
        self.assertEqual(
            lines[0],
            "Analysis unavailable or incomplete · cached evidence hidden")

    def test_out_of_range_alignment_shows_unavailable(self):
        # B7: matrix alignment_pct -5 / 150, not "-5% aligned".
        for value in (-5, 150):
            packets = self._packets(
                matrix=("{generated_utc:'2026-12-31T00:00:00+00:00',"
                        "coverage_pct:80,alignment_pct:" + str(value) + ","
                        "available_timeframes:['M5'],"
                        "required_timeframes:['M5']}"))
            lines = self._status_lines(packets)
            self.assertIn("alignment unavailable", lines[2],
                          value)

    def test_in_range_alignment_still_renders(self):
        packets = self._packets(
            matrix=("{generated_utc:'2026-12-31T00:00:00+00:00',"
                    "coverage_pct:80,alignment_pct:75,"
                    "available_timeframes:['M5'],"
                    "required_timeframes:['M5']}"))
        lines = self._status_lines(packets)
        self.assertIn("75% aligned", lines[2])

    def test_smc_bias_alignment_out_of_range(self):
        # B8: smc mtf alignment_pct -5 / 150.
        for value in (-5, 150):
            body = (
                "DATA.smc={generated_utc:'2026-12-31T00:00:00+00:00',"
                "mtf_structure:{bias:'BULLISH',alignment_pct:" +
                str(value) + "},timeframes:{}};\n"
                "renderSMC();\n"
                "console.log(document.querySelector('#smcBias').textContent);\n")
            lines = self._radar_script(body)
            self.assertIn("alignment unavailable", lines[0], value)

    def test_ma_bias_alignment_out_of_range(self):
        # B8: ma mtf alignment_pct -5 / 150.
        for value in (-5, 150):
            body = (
                "DATA.ma={generated_utc:'2026-12-31T00:00:00+00:00',"
                "mtf_momentum:{bias:'BULLISH',alignment_pct:" +
                str(value) + "},timeframes:{}};\n"
                "renderMomentum();\n"
                "console.log(document.querySelector('#momBias').textContent);\n")
            lines = self._radar_script(body)
            self.assertIn("alignment unavailable", lines[0], value)

    def test_non_enum_smc_trend_falls_back_to_wait(self):
        # B9: structure.trend 5 rendered as "5" before.
        body = (
            "DATA.smc={generated_utc:'2026-12-31T00:00:00+00:00',"
            "timeframes:{M5:{structure:{trend:5}}}};\n"
            "renderSMC();\n"
            "console.log(document.querySelector('#smcMap').innerHTML);\n")
        lines = self._radar_script(body)
        self.assertIn("M5 · WAIT", lines[0])
        self.assertNotIn("· 5", lines[0])

    def test_genuine_smc_trends_still_render(self):
        # TRANSITION / INSUFFICIENT are real engine values and
        # must not be flattened to WAIT.
        for trend in ("BULLISH", "BEARISH", "TRANSITION",
                      "INSUFFICIENT"):
            body = (
                "DATA.smc={generated_utc:'2026-12-31T00:00:00+00:00',"
                "timeframes:{M5:{structure:{trend:'" + trend + "'}}}};\n"
                "renderSMC();\n"
                "console.log(document.querySelector('#smcMap').innerHTML);\n")
            lines = self._radar_script(body)
            self.assertIn("M5 · " + trend, lines[0], trend)

    def test_non_enum_ma_bias_falls_back_to_neutral(self):
        # B9: per-frame ma bias 5 rendered as "5" before.
        body = (
            "DATA.ma={generated_utc:'2026-12-31T00:00:00+00:00',"
            "timeframes:{M5:{bias:5,rsi:{rsi_14:50}}}};\n"
            "renderMomentum();\n"
            "console.log(document.querySelector('#momentum').innerHTML);\n")
        lines = self._radar_script(body)
        self.assertIn("M5 · NEUTRAL", lines[0])
        self.assertNotIn("· 5", lines[0])

    def test_non_object_fvg_skipped(self):
        # B12: nearest_actionable_fvg "boom" rendered an
        # "undefined" zone row before.
        body = (
            "DATA.fib={generated_utc:'2026-12-31T00:00:00+00:00',"
            "timeframes:{M15:{nearest_actionable_fvg:'boom',atr:10}}};\n"
            "renderZones();\n"
            "console.log(document.querySelector('#zones').innerHTML);\n")
        lines = self._radar_script(body)
        self.assertIn("Zone map waiting for data.", lines[0])
        self.assertNotIn("undefined", lines[0])

    def test_non_enum_fvg_type_not_echoed(self):
        # B13: type 5 rendered "5 FVG" before.
        body = (
            "DATA.fib={generated_utc:'2026-12-31T00:00:00+00:00',"
            "timeframes:{M15:{nearest_actionable_fvg:{type:5,"
            "low:90000,high:91000,proximity_atr:0.5,"
            "quality_score:80,revisit_state:'tapped'},atr:10}}};\n"
            "renderZones();\n"
            "console.log(document.querySelector('#zones').innerHTML);\n")
        lines = self._radar_script(body)
        self.assertIn("M15 · FVG · tapped", lines[0])
        self.assertNotIn("5 FVG", lines[0])

    def test_genuine_fvg_type_still_renders(self):
        body = (
            "DATA.fib={generated_utc:'2026-12-31T00:00:00+00:00',"
            "timeframes:{M15:{nearest_actionable_fvg:{type:'BULLISH',"
            "low:90000,high:91000,proximity_atr:0.5,"
            "quality_score:80,revisit_state:'tapped'},atr:10}}};\n"
            "renderZones();\n"
            "console.log(document.querySelector('#zones').innerHTML);\n")
        lines = self._radar_script(body)
        self.assertIn("M15 · BULLISH FVG · tapped", lines[0])


if __name__ == "__main__":
    unittest.main()
