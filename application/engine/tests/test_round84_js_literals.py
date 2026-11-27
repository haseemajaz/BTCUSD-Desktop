"""Round 84 Bundle 4 guard: no colour literals in view scripts.

After Round 83 (dashboard draw() + style attributes) the remaining
JS colour literals lived in secondary widgets: dashboard's equity /
Monte-Carlo charts and grade colours, backtest's chart builders, and
workspace's paper-trade canvas, which carried hand-tuned near-token
hexes (#89ddb0 for --green, #ff9b9e for --red, …) that ignored the
light theme entirely. Round 84 routes them all through readPalette()
/ paletteRgba() / themeChartDefaults() (plus a new --on-red token for
badge text on red). This guard scans the inline scripts of the four
converted views plus the shared JS files and trade_setup:

- no quoted hex literals and no rgb()/rgba() literals, except the
  established PALETTE fallback idiom
  (typeof PALETTE!=="undefined" ? PALETTE.x : "#darkvalue"), whose
  literal only renders when theme_shared.js itself failed to load.

market_terminal.html joined in Bundle 5: its only remaining hexes
are the stored-data colour keys (THEME_COLOR_TOKENS keys and the
DRAW_COLOR/FIB_COLOR definitions — drawings persist the dark hex and
themeColor() translates via the --chart-* tokens), which this guard
strips before scanning.
"""
import re
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
HTML_VIEWS = ("dashboard.html", "backtest.html", "radar.html",
              "workspace.html", "market_terminal.html")
DATA_KEYS = re.compile(
    r"const THEME_COLOR_TOKENS=\{[^}]*\};"
    r"|const DRAW_COLOR='#[0-9a-fA-F]+',FIB_COLOR='#[0-9a-fA-F]+';")
JS_FILES = ("theme_shared.js", "backtest_shared.js",
            "publication_guard.js")
FALLBACK = re.compile(
    r'PALETTE\.\w+\s*[:|]{1,2}\s*["\']#[0-9a-fA-F]{3,8}["\']')
HEX = re.compile(r'["\']#[0-9a-fA-F]{3,8}["\']')
RGBA = re.compile(r'rgba?\([^)]*[0-9][^)]*\)')
SCRIPT = re.compile(r"<script>(.*?)</script>", re.S)


def violations(text):
    text = FALLBACK.sub("", text)
    return HEX.findall(text) + RGBA.findall(text)


class JsColourLiteralTests(unittest.TestCase):
    def test_view_scripts_have_no_colour_literals(self):
        for name in HTML_VIEWS:
            scripts = "\n".join(
                SCRIPT.findall((ENGINE / name).read_text()))
            if name == "market_terminal.html":
                scripts = DATA_KEYS.sub("", scripts)
            self.assertEqual(violations(scripts), [], name)

    def test_shared_js_files_have_no_colour_literals(self):
        for name in JS_FILES:
            text = (ENGINE / name).read_text()
            if name == "theme_shared.js":
                # paletteRgba() is the sanctioned rgba() constructor;
                # its own body is not a colour literal.
                start = text.index("function paletteRgba")
                end = text.index("\n}", start) + 2
                text = text[:start] + text[end:]
            self.assertEqual(violations(text), [], name)

    def test_trade_setup_script_has_no_colour_literals(self):
        scripts = "\n".join(SCRIPT.findall(
            (ENGINE.parent / "trade_setup.html").read_text()))
        self.assertEqual(violations(scripts), [])


if __name__ == "__main__":
    unittest.main()
