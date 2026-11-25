"""Round 83 Bundle 4: colour-guard scope extension.

The Round 78/81 colour guards scan CSS rules and <style> blocks; the
Round 82 font guard closed style attributes for font-size. Colour
literals in style attributes and in the dashboard's hand-rolled canvas
chart still escaped. This guard closes both:

- no hex or rgba() colour literal in any style="..." attribute in any
  view (the dashboard pattern chips and the #bcontext line now read
  --chip-*/--glass tokens);
- no colour literal inside dashboard's canvas draw() function (it reads
  readPalette()/paletteRgba() from theme_shared.js);
- paletteRgba itself is exercised through the node harness: exact
  rgba() derivation from a palette hex, pass-through for non-hex input.
"""
import re
import unittest
from pathlib import Path

from tests.node_harness import extract_function, run_node

ENGINE = Path(__file__).resolve().parent.parent
VIEWS = {
    "dashboard": ENGINE / "dashboard.html",
    "backtest": ENGINE / "backtest.html",
    "radar": ENGINE / "radar.html",
    "workspace": ENGINE / "workspace.html",
    "market_terminal": ENGINE / "market_terminal.html",
    "trade_setup": ENGINE.parent / "trade_setup.html",
}
COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|rgba?\(")


def style_attributes(text):
    return re.findall(r'style="([^"]*)"', text)


class StyleAttributeColourTests(unittest.TestCase):
    def test_no_colour_literals_in_style_attributes(self):
        offenders = {}
        for name, path in VIEWS.items():
            # Style attributes containing ${ are JS-generated markup
            # whose values come from data (market_terminal's object
            # colour custom property), not static literals.
            bad = [s for s in style_attributes(path.read_text())
                   if "${" not in s and COLOUR.search(s)]
            if bad:
                offenders[name] = bad
        self.assertEqual(offenders, {})

    def test_dashboard_chips_use_token_classes(self):
        text = VIEWS["dashboard"].read_text()
        for cls in ("pp kz", "pp fb", "pp hf", "pp pb"):
            self.assertIn(f'class="{cls}"', text)
        for token in ("--chip-kz", "--chip-fib", "--chip-htf",
                      "--chip-prob"):
            self.assertIn(token, text)


class CanvasColourTests(unittest.TestCase):
    def test_draw_function_has_no_colour_literals(self):
        text = VIEWS["dashboard"].read_text()
        body = extract_function(text, "draw")
        self.assertNotRegex(body, r'["\']#[0-9a-fA-F]{3,8}["\']')
        self.assertNotIn("rgba(", body.replace("paletteRgba(", ""))
        self.assertIn("PALETTE", body)

    def test_palette_rgba_derives_and_passes_through(self):
        src = (ENGINE / "theme_shared.js").read_text()
        fn = extract_function(src, "paletteRgba")
        result = run_node(
            fn + "\nconsole.log([paletteRgba('#88ddba',.72),"
                 "paletteRgba('#f0b429',0.45),"
                 "paletteRgba('var(--x)',.5)].join('|'))")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout.strip(),
            "rgba(136,221,186,0.72)|rgba(240,180,41,0.45)|var(--x)")

    def test_read_palette_exposes_canvas_keys(self):
        src = (ENGINE / "theme_shared.js").read_text()
        for key in ("purple", "onAccent", "grid", "chipHtf", "chartUp",
                    "chartDown", "candleDown"):
            self.assertIn(key, src)


if __name__ == "__main__":
    unittest.main()
