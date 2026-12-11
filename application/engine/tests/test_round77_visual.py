"""Round 77 Bundle 5 (Visual Bundle B) regression tests.

Pins: one light theme in shared.css (the terminal's four conflicting
blocks are gone), AA contrast for the token text pairs and the 3:1
border floor in both themes, a theme toggle in every view, the
terminal canvas reading --chart-* tokens, sortable strategy table,
and the toast close as a real button.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
APP = ENGINE.parent
sys.path.insert(0, str(ENGINE))


def _tokens(block: str) -> dict:
    return {m.group(1): m.group(2).strip()
            for m in re.finditer(r"(--[\w-]+)\s*:\s*([^;]+);", block)}


def _block(css: str, selector: str) -> str:
    m = re.search(re.escape(selector) + r"\{(.*?)\n\}", css, re.S)
    assert m, selector
    return m.group(1)


def _lum(hexs: str) -> float:
    h = hexs.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def _ratio(a: str, b: str) -> float:
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


class ContrastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        css = (ENGINE / "shared.css").read_text(encoding="utf-8")
        cls.dark = _tokens(_block(css, ":root"))
        cls.light = _tokens(_block(css, ":root.light"))

    def test_dark_pairs(self):
        t = self.dark
        for fg, bg, floor in (("--text", "--bg", 4.5), ("--muted", "--bg", 4.5),
                              ("--muted2", "--bg", 4.5), ("--text", "--panel", 4.5),
                              ("--bdr", "--bg", 3.0), ("--bdr", "--panel2", 3.0)):
            with self.subTest(fg=fg, bg=bg):
                self.assertGreaterEqual(_ratio(t[fg], t[bg]), floor)

    def test_light_pairs(self):
        t = self.light
        for fg, bg, floor in (("--text", "--bg", 4.5), ("--muted", "--panel", 4.5),
                              ("--muted2", "--panel", 4.5), ("--blue", "--panel", 4.5),
                              ("--green", "--panel", 4.5), ("--red", "--panel", 4.5),
                              ("--bdr", "--panel", 3.0), ("--bdr", "--panel2", 3.0)):
            with self.subTest(fg=fg, bg=bg):
                self.assertGreaterEqual(_ratio(t[fg], t[bg]), floor)

    def test_light_block_is_complete(self):
        for name in ("--bg", "--panel", "--panel2", "--text", "--muted", "--muted2",
                     "--bdr", "--line", "--chart", "--chart-grid", "--green", "--red",
                     "--amber", "--blue", "--chart-up", "--chart-down", "--chart-text"):
            self.assertIn(name, self.light)
        for name in ("--chart-up", "--chart-ema8", "--chart-vwap", "--chart-amber"):
            self.assertIn(name, self.dark)


class ThemeStructureTests(unittest.TestCase):
    def test_terminal_light_blocks_consolidated(self):
        text = (ENGINE / "market_terminal.html").read_text(encoding="utf-8")
        own = re.sub(r"/\* SHARED-DESIGN-TOKENS:BEGIN.*?SHARED-DESIGN-TOKENS:END \*/",
                     "", text, flags=re.S)
        self.assertNotIn(":root.light{--", own)
        self.assertIn("chartPalette()", text)
        self.assertNotIn("const colors=new Proxy({up:", text)

    def test_every_view_has_a_working_toggle(self):
        for path in (ENGINE / "dashboard.html", ENGINE / "backtest.html",
                     ENGINE / "radar.html", ENGINE / "workspace.html",
                     ENGINE / "market_terminal.html", APP / "trade_setup.html"):
            with self.subTest(view=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertIn("theme-toggle", text)
                self.assertIn("btcusd_theme", text)
                self.assertIn("toggleTheme", text)
        for name in ("dashboard.html", "backtest.html", "radar.html", "workspace.html"):
            text = (ENGINE / name).read_text(encoding="utf-8")
            self.assertIn("localStorage.getItem('btcusd_theme')", text)


class BacktestTableTests(unittest.TestCase):
    def test_sortable_markup(self):
        text = (ENGINE / "backtest.html").read_text(encoding="utf-8")
        # 7 strategy-table headers + 12 Round 93 run-history/compare.
        self.assertEqual(text.count('scope="col"'), 19)
        self.assertIn("function sortStrat(", text)
        self.assertIn("aria-sort", text)

    @unittest.skipUnless(shutil.which("node"), "Node required")
    def test_sorting_reorders_rows(self):
        backtest = (ENGINE / "backtest.html").read_text(encoding="utf-8")
        shared = (ENGINE / "backtest_shared.js").read_text(encoding="utf-8")

        def extract(text, name):
            m = re.search(r"^function " + re.escape(name) + r"\(", text, re.M)
            tail = text[m.start():]
            return tail[:re.search(r"^}", tail, re.M).end()]

        decl = re.search(r"^let stratEntries=\[\].*$", backtest, re.M).group(0)
        script = """
const tbody={innerHTML:''};
const document={getElementById:()=>tbody,querySelectorAll:()=>[],querySelector:()=>null};
""" + shared + "\n" + decl + "\n" + extract(backtest, "col") + "\n" + \
            extract(backtest, "renderStratTable") + "\n" + \
            extract(backtest, "sortStrat") + "\n" + \
            extract(backtest, "paintStratTable") + """
const assert=require('node:assert/strict');
const mk=(total,total_r)=>({total,win_rate:50,total_r,avg_r:total_r});
renderStratTable({Alpha:mk(10,5),Beta:mk(20,-3)});
assert.ok(tbody.innerHTML.indexOf('Alpha')<tbody.innerHTML.indexOf('Beta'));
sortStrat('total_r'); // descending first: Alpha (5) before Beta (-3)
assert.ok(tbody.innerHTML.indexOf('Alpha')<tbody.innerHTML.indexOf('Beta'));
sortStrat('total_r'); // toggled ascending: Beta first
assert.ok(tbody.innerHTML.indexOf('Beta')<tbody.innerHTML.indexOf('Alpha'));
console.log('ok');
"""
        result = subprocess.run(["node", "-e", script],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)


class ToastTests(unittest.TestCase):
    def test_toast_close_is_a_button(self):
        text = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn('<button type="button" class="toast-close"', text)
        self.assertNotIn('<span class="toast-close"', text)


if __name__ == "__main__":
    unittest.main()
