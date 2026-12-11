"""Round 94 Bundle B: filter persistence + shortcut-help parity."""
import unittest
from pathlib import Path

from node_harness import extract_function, run_node

ENGINE = Path(__file__).resolve().parent.parent


def read(name):
    return (ENGINE / name).read_text(encoding="utf-8")


class SharedHelperTests(unittest.TestCase):
    def test_prefs_roundtrip_and_storage_failure_warning(self):
        theme = read("theme_shared.js")
        script = (
            "const store={};let warned='';"
            "global.localStorage={getItem:k=>store[k]??null,"
            "setItem:(k,v)=>{store[k]=v},removeItem:k=>{delete store[k]}};"
            "global.document={getElementById:()=>null,body:{prepend(){}}};"
            + extract_function(theme, "viewStorageWarning") + "\n"
            + extract_function(theme, "readViewPrefs") + "\n"
            + extract_function(theme, "writeViewPrefs") + "\n"
            + extract_function(theme, "clearViewPrefs") + "\n"
            "writeViewPrefs('k',{a:1});"
            "console.log(JSON.stringify(readViewPrefs('k')));"
            "clearViewPrefs('k');"
            "console.log(JSON.stringify(readViewPrefs('k')));"
            "store.bad='[1,2]';"
            "console.log(JSON.stringify(readViewPrefs('bad')));"
            "global.localStorage={getItem(){throw Error('denied')},"
            "setItem(){throw Error('denied')},removeItem(){throw Error('x')}};"
            "global.document={getElementById:()=>({set textContent(v){warned=v},"
            "set hidden(v){}}),body:{prepend(){}}};"
            "console.log(JSON.stringify(readViewPrefs('k')));"
            "console.log(writeViewPrefs('k',{}));"
            "console.log(warned.includes('storage unavailable'));"
        )
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip().splitlines(),
                         ['{"a":1}', "null", "null", "null", "false", "true"])


class ViewWiringTests(unittest.TestCase):
    def test_dashboard_persistence_and_reset(self):
        text = read("dashboard.html")
        for needle in ("btcusd_dashboard_filters", "restoreDashboardPrefs()",
                       "resetDashboardFilters", "paperEqLoad(paperEqRange)",
                       "installShortcutHelp('Dashboard keyboard shortcuts'",
                       'onclick="showShortcutHelp()"'):
            self.assertIn(needle, text)
        # Validated restore: only known keys/ranges are applied.
        self.assertIn("['rr','conf','session']", text)
        self.assertIn("['session','week','all'].includes(prefs.equityRange)",
                      text)

    def test_radar_persistence_and_clear(self):
        text = read("radar.html")
        for needle in ("btcusd_radar_filters", "restoreRadarFilters()",
                       "radarFilterChanged", "clearViewPrefs('btcusd_radar_filters')",
                       "installShortcutHelp('Radar keyboard shortcuts'"):
            self.assertIn(needle, text)
        self.assertIn("['','BUY','SELL'].includes(prefs.side)", text)
        self.assertIn("['','A','B','C'].includes(prefs.grade)", text)

    def test_workspace_journal_persistence_and_reset(self):
        text = read("workspace.html")
        for needle in ("btcusd_workspace_journal_filters",
                       "restoreJournalFilters()", "clearJournalFilters",
                       "pendingJournalSetup", "pendingJournalTag",
                       'installShortcutHelp("Workspace keyboard shortcuts"'):
            self.assertIn(needle, text)
        self.assertIn(
            '["ALL", "OPEN", "WIN", "LOSS", "INCONCLUSIVE"].includes(prefs.outcome)',
            text)

    def test_backtest_shortcut_help(self):
        text = read("backtest.html")
        self.assertIn("installShortcutHelp('Research keyboard shortcuts'", text)
        self.assertIn('onclick="showShortcutHelp()"', text)

    def test_shortcut_lists_match_actual_handlers(self):
        # Dashboard Esc/tab-arrow handlers exist; workspace Esc layout
        # handler exists; radar/backtest claim only ?/Tab/Esc.
        self.assertIn("dismissConnectionNotice", read("dashboard.html"))
        self.assertIn('event.key === "Escape"', read("workspace.html"))
        for name in ("radar.html", "backtest.html"):
            text = read(name)
            self.assertNotIn("'Esc','Dismiss", text)


if __name__ == "__main__":
    unittest.main()
