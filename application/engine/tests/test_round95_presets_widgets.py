"""Round 95 Bundle C: radar presets + dashboard widget visibility."""
import json
import unittest
from pathlib import Path

from node_harness import extract_function, run_node

ENGINE = Path(__file__).resolve().parent.parent


def read(name):
    return (ENGINE / name).read_text(encoding="utf-8")


class RadarPresetTests(unittest.TestCase):
    def test_normalize_validates_caps_and_dedupes(self):
        radar = read("radar.html")
        script = (
            "const RADAR_PRESET_CAP=12;\n"
            + extract_function(radar, "normalizeRadarPresets") + "\n"
            "const raw=["
            "{name:' London ',timeframe:'M15',side:'BUY',grade:'A'},"
            "{name:'london',timeframe:'H1',side:'SELL',grade:'B'},"
            "{name:'bad tf',timeframe:'M2',side:'BUY',grade:'A'},"
            "{name:'bad side',timeframe:'M15',side:'LONG',grade:'A'},"
            "{name:'bad grade',timeframe:'M15',side:'BUY',grade:'D'},"
            "{name:'',timeframe:'',side:'',grade:''},"
            "'junk',null,"
            "{name:'x'.repeat(33),timeframe:'',side:'',grade:''},"
            "{name:'All',timeframe:'',side:'',grade:''}];"
            "console.log(JSON.stringify(normalizeRadarPresets(raw)));"
            "console.log(JSON.stringify(normalizeRadarPresets('nope')));"
            "const many=Array.from({length:20},(_,i)=>({name:'p'+i,"
            "timeframe:'',side:'',grade:''}));"
            "console.log(normalizeRadarPresets(many).length);"
        )
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(json.loads(lines[0]), [
            {"name": "London", "timeframe": "M15", "side": "BUY",
             "grade": "A"},
            {"name": "All", "timeframe": "", "side": "", "grade": ""}])
        self.assertEqual(json.loads(lines[1]), [])
        self.assertEqual(lines[2], "12")

    def test_preset_ui_and_persistence_wiring(self):
        text = read("radar.html")
        for needle in ('id="radarPresetSelect"', 'id="radarPresetName"',
                       'id="saveRadarPreset"', 'id="deleteRadarPreset"',
                       "btcusd_radar_presets", "applyRadarPreset()",
                       "saveRadarPreset()", "deleteRadarPreset()",
                       "renderRadarPresets('')", "RADAR_PRESET_CAP=12"):
            self.assertIn(needle, text)
        # Manual filter change deselects the preset; clear keeps them.
        self.assertIn("radarPresetApplying", text)
        clear = text.split("function clearRadarFilters(){", 1)[1][:400]
        self.assertNotIn("btcusd_radar_presets", clear)


class DashboardWidgetTests(unittest.TestCase):
    def test_normalize_widgets_validated(self):
        dash = read("dashboard.html")
        script = (
            "const DASHBOARD_WIDGETS=['signals','chart','account',"
            "'equity','readiness','research'];\n"
            + extract_function(dash, "normalizeDashboardWidgets") + "\n"
            "console.log(JSON.stringify(normalizeDashboardWidgets("
            "{equity:false,chart:'yes',evil:false})));"
            "console.log(JSON.stringify(normalizeDashboardWidgets(null)));"
            "console.log(JSON.stringify(normalizeDashboardWidgets([1])));"
        )
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = [json.loads(line)
                 for line in result.stdout.strip().splitlines()]
        self.assertFalse(lines[0]["equity"])
        self.assertTrue(lines[0]["chart"])       # non-boolean ignored
        self.assertNotIn("evil", lines[0])
        self.assertTrue(all(lines[1].values()))
        self.assertTrue(all(lines[2].values()))

    def test_widget_markup_and_persistence(self):
        text = read("dashboard.html")
        for key in ("signals", "chart", "account", "equity",
                    "readiness", "research"):
            self.assertIn(f'data-widget="{key}"', text)
            self.assertIn(f'data-widget-toggle="{key}"', text)
        self.assertIn('id="widget-reset"', text)
        self.assertIn("widgets:dashboardWidgets", text)
        self.assertIn(
            "dashboardWidgets=normalizeDashboardWidgets(prefs.widgets)",
            text)
        self.assertIn("applyDashboardWidgets();", text)

    def test_hidden_panels_stop_polls_and_resume(self):
        text = read("dashboard.html")
        # Equity poll + initial load gated on visibility.
        self.assertIn(
            "setInterval(()=>{if(dashboardWidgetVisible('equity'))"
            "paperEqLoad(paperEqRange);},60000)", text)
        self.assertIn(
            "if(dashboardWidgetVisible('equity'))paperEqLoad(paperEqRange);",
            text)
        # Main state poll stops only when every main panel is hidden.
        self.assertIn("dashboardMainPollNeeded()", text)
        self.assertIn(
            "setInterval(()=>{if(dashboardMainPollNeeded())"
            "fetchRender();},3000)", text)
        # Backtest poll gated on the research panel.
        self.assertIn("dashboardWidgetVisible('research')", text)
        # Showing a panel resumes its load immediately.
        self.assertIn("resumeDashboardWidget(key)", text)
        self.assertIn("resetDashboardWidgets()", text)


if __name__ == "__main__":
    unittest.main()
