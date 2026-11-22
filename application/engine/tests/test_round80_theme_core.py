"""Round 80 Bundle 4: the shared theme core.

Before this bundle the five served views carried six divergent
toggleTheme bodies and two readPalette bodies (the terminal's
via its own storage helper, the workspace's in a different code
style). Now theme_shared.js holds the one persisted toggle +
palette read + Chart defaults refresh, served at
/theme-shared.js; each view loads it and registers only its
refresh tail via window.__onThemeToggle. trade_setup.html is a
standalone document (own token block, handed to WebView2 as raw
HTML) and keeps its local toggle by design.
"""
import re
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
SERVED = ["dashboard.html", "backtest.html", "radar.html",
          "workspace.html", "market_terminal.html"]


def read(name):
    return (ENGINE / name).read_text(encoding="utf-8")


class ThemeCoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.theme = read("theme_shared.js")
        cls.server = read("server.py")
        cls.views = {name: read(name) for name in SERVED}

    def test_core_defines_the_shared_functions(self):
        for fn in ("function readPalette(){", "function toggleTheme(){",
                   "function themeChartDefaults(){"):
            self.assertIn(fn, self.theme)
        self.assertIn("localStorage.setItem('btcusd_theme'", self.theme)
        self.assertIn("window.__onThemeToggle", self.theme)

    def test_server_serves_theme_core_without_caching(self):
        self.assertIn('@app.route("/theme-shared.js")', self.server)
        self.assertIn('"/theme-shared.js"', self.server)

    def test_each_view_loads_core_and_registers_refresh(self):
        for name, text in self.views.items():
            with self.subTest(view=name):
                self.assertIn('<script src="/theme-shared.js"></script>',
                              text)
                self.assertIn("window.__onThemeToggle", text)
                self.assertIn('onclick="toggleTheme()"', text)

    def test_no_view_redefines_the_core_functions(self):
        for name, text in self.views.items():
            with self.subTest(view=name):
                self.assertNotIn("function toggleTheme(", text)
                self.assertNotIn("function readPalette(", text)

    def test_palette_consumers_keep_their_binding(self):
        for name in ("dashboard.html", "backtest.html"):
            self.assertIn("let PALETTE=readPalette()", self.views[name])

    def test_trade_setup_keeps_its_standalone_toggle(self):
        setup = (ENGINE.parent / "trade_setup.html").read_text(
            encoding="utf-8")
        self.assertIn("function toggleTheme", setup)
        self.assertNotIn("/theme-shared.js", setup)


if __name__ == "__main__":
    unittest.main()
