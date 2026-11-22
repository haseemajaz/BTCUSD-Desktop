"""Round 76 Visual Bundle A + JS fixes regression tests.

Covers: skip links in every view, shared.css skip-link + forced-colors
rules, the comfort-layout single source (shared_layout.css), dashboard
landmarks/headings/aria-live, the workspace sticky bar, canvas palette
tokens (dashboard + backtest), dashboard devicePixelRatio scaling, list
render diffing + escaping helpers, and the removal of native alert()
from the dashboard and radar export flows.
"""
import re
import sys
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
ROOT = ENGINE.parent.parent
sys.path.insert(0, str(ENGINE))

VIEWS = {
    "workspace.html": ENGINE / "workspace.html",
    "dashboard.html": ENGINE / "dashboard.html",
    "market_terminal.html": ENGINE / "market_terminal.html",
    "radar.html": ENGINE / "radar.html",
    "backtest.html": ENGINE / "backtest.html",
    "trade_setup.html": ROOT / "application" / "trade_setup.html",
}


def _read(path):
    return path.read_text(encoding="utf-8")


class TestSkipLinksAndSharedLayer(unittest.TestCase):
    def test_every_view_has_a_skip_link(self):
        for name, path in VIEWS.items():
            self.assertIn('class="skip-link" href="#', _read(path), name)

    def test_skip_targets_exist(self):
        # Each view's skip link points at a fragment that exists in it:
        # #main for the four views standardised in Round 76, the
        # pre-existing #market (workspace) and #setup (trade popup).
        for name, path in VIEWS.items():
            text = _read(path)
            target = re.search(r'class="skip-link" href="#([^"]+)"', text).group(1)
            self.assertIn(f'id="{target}"', text, f"{name} -> #{target}")

    def test_shared_css_carries_skip_and_forced_colors(self):
        css = _read(ENGINE / "shared.css")
        self.assertIn(".skip-link{", css)
        self.assertIn("@media (forced-colors: active)", css)
        self.assertIn("Highlight", css)

    def test_comfort_layout_single_source(self):
        layout = _read(ENGINE / "shared_layout.css")
        self.assertGreater(len(layout), 8000)
        for name in ("dashboard.html", "market_terminal.html", "radar.html"):
            text = _read(VIEWS[name])
            match = re.search(r'<style id="desktop-comfort-layout">\n(.*?)\n</style>',
                              text, re.DOTALL)
            self.assertIsNotNone(match, name)
            self.assertEqual(match.group(1), layout.strip(), name)


class TestDashboardSemantics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = _read(VIEWS["dashboard.html"])

    def test_column_headings_present(self):
        for heading in ("Signals &amp; setups", "Chart &amp; analysis",
                        "Account &amp; tools"):
            self.assertIn(f'<h2 class="visually-hidden">{heading}</h2>', self.html)

    def test_connection_status_is_aria_live(self):
        self.assertIn('id="cl" role="status" aria-live="polite"', self.html)

    def test_backtest_has_main_landmark(self):
        html = _read(VIEWS["backtest.html"])
        self.assertIn('<main class="page" id="main">', html)
        self.assertIn('</main><!-- /page -->', html)


class TestWorkspaceStickyBar(unittest.TestCase):
    def test_top_bar_is_sticky(self):
        html = _read(VIEWS["workspace.html"])
        top = re.search(r"\.top \{(.*?)\}", html, re.DOTALL).group(1)
        self.assertIn("position: sticky", top)
        self.assertIn("top: 0", top)


class TestCanvasPaletteAndDpr(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dash = _read(VIEWS["dashboard.html"])
        cls.back = _read(VIEWS["backtest.html"])

    def test_dashboard_palette_from_tokens(self):
        # Round 77: the palette is a refreshable readPalette() (theme
        # toggle re-reads it); the token-sourced invariant is unchanged.
        # Round 80: readPalette() itself moved to the shared theme
        # core (theme_shared.js); the dashboard loads it and keeps
        # its PALETTE binding + registration.
        theme = _read(ENGINE / "theme_shared.js")
        self.assertIn("function readPalette()", theme)
        self.assertIn('<script src="/theme-shared.js"></script>', self.dash)
        self.assertIn("let PALETTE=readPalette()", self.dash)
        self.assertIn("getPropertyValue(k)", theme)
        self.assertIn("PALETTE.green", self.dash)
        self.assertNotIn('"#00e096"', theme.split("function readPalette()")[1])
        self.assertNotIn('"#ff3355"', theme.split("function readPalette()")[1])

    def test_dashboard_dpr_scaling(self):
        self.assertIn("window.devicePixelRatio", self.dash)
        self.assertIn("ctx.setTransform(dpr,0,0,dpr,0,0)", self.dash)
        self.assertIn("W=canvas.clientWidth,H=canvas.clientHeight", self.dash)

    def test_backtest_palette_from_tokens(self):
        self.assertIn("let PALETTE=readPalette()", self.back)
        self.assertIn("PALETTE.green", self.back)
        self.assertIn("PALETTE.bitcoin", self.back)
        self.assertNotIn("'#00e096'", self.back)


class TestDashboardJsFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dash = _read(VIEWS["dashboard.html"])
        cls.radar = _read(VIEWS["radar.html"])

    def test_escaping_helper_and_uses(self):
        self.assertIn("function esc(v)", self.dash)
        self.assertIn("esc(s.name)", self.dash)
        self.assertIn("esc(lead.name)", self.dash)
        self.assertIn("esc(su.newsRisk.label)", self.dash)

    def test_render_diffing(self):
        self.assertIn("function setListHTML(el,html)", self.dash)
        self.assertIn("_markupCache", self.dash)
        self.assertIn("setListHTML(list,uniq.slice(0,30)", self.dash)
        self.assertIn("setListHTML(list, setups.map", self.dash)

    def test_no_native_alerts(self):
        self.assertNotIn("alert(", self.dash)
        self.assertNotIn("alert(", self.radar)

    def test_shortcut_hint_present(self):
        self.assertIn('id="kbd-help"', self.dash)


if __name__ == "__main__":
    unittest.main()
