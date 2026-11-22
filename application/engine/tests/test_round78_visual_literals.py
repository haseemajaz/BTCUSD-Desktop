"""Round 78 Bundle 4: light mode, pixel-complete.

The Round 78 audit counted 174 dark-literal structural declarations
(background / text colour with luminance < 0.25) in view-owned CSS —
they painted dark regardless of theme, so Round 77's light theme was
token-deep only. Bundle 4 mapped them to tokens by role. This test
re-runs the audit's measurement and requires every remaining dark
literal to be on the explicit allowlist:

- #000 as text colour: black text on accent fills (buy/watch
  badges) — the fills are theme-invariant saturated colours and the
  pairing is deliberate in both themes.
- #1676df as background: radar's primary-button brand gradient
  stop; white text on it passes in both themes by design.
- #082536 as text colour: near-black text on the trade-setup arm
  button's theme-invariant bright cyan (#70d4ff) fill.

Anything else dark-literal in a structural declaration fails here
and needs either a token mapping or a justified allowlist entry.

Round 79 Bundle 1 extends the same rule to static inline styles:
the Round 79 audit found the two dashboard accent buttons pairing
hard-coded near-black text with accent fills that flip dark in
light mode (3.22:1 and 2.89:1). They now use var(--on-accent);
INLINE_ALLOWED starts empty — any dark structural literal in a
static style attribute needs the same justification bar.

Round 79 Bundle 5 extends it to the border family (border*,
outline, box-shadow): the neutral structural greys mapped to
--bdr/--bdr2, the bright blue focus/active family to --blue, and
near-token chromatics to --amber/--green/--red. BORDER_ALLOWED
keeps four muted semantic tints whose mid luminance reads in
both themes by design (warning gold-brown, muted error red,
workspace golds).
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
APP = ENGINE.parent

ALLOWED = {("#000", "color"), ("#1676df", "background"),
           ("#082536", "color")}

INLINE_ALLOWED: set = set()

BORDER_ALLOWED = {"#8a7047", "#b37180", "#d1a15e", "#d6ac68"}
LAYOUT_CSS = ENGINE / "shared_layout.css"

VIEWS = [ENGINE / "dashboard.html", ENGINE / "backtest.html",
         ENGINE / "radar.html", ENGINE / "workspace.html",
         ENGINE / "market_terminal.html", APP / "trade_setup.html"]


def _lum(hexs: str) -> float:
    h = hexs.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def _own_css(text: str) -> str:
    css = " ".join(re.findall(r"<style[^>]*>(.*?)</style>", text, re.S))
    css = re.sub(r"/\* SHARED-DESIGN-TOKENS:BEGIN.*?SHARED-DESIGN-TOKENS:END \*/",
                 "", css, flags=re.S)
    css = re.sub(r"/\* SHARED-LAYOUT:BEGIN.*?SHARED-LAYOUT:END \*/",
                 "", css, flags=re.S)
    return css


class DarkLiteralTests(unittest.TestCase):
    def test_no_dark_structural_literals_outside_allowlist(self):
        offenders = []
        for path in VIEWS:
            css = _own_css(path.read_text(encoding="utf-8"))
            for prop, val in re.findall(
                    r"(?<![-\w])(background(?:-color)?|color)\s*:\s*([^;}]+)",
                    css):
                kind = "background" if prop.startswith("background") else "color"
                for h in re.findall(
                        r"#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3}(?![0-9a-fA-F])", val):
                    if _lum(h) < 0.25 and (h.lower(), kind) not in ALLOWED:
                        offenders.append(f"{path.name}: {prop}: {h}")
        self.assertEqual(offenders, [])

    def test_allowlist_entries_still_exist(self):
        # Guards against the allowlist silently becoming fiction: if a
        # listed literal disappears, its entry must be removed too.
        seen = set()
        for path in VIEWS:
            css = _own_css(path.read_text(encoding="utf-8"))
            for prop, val in re.findall(
                    r"(?<![-\w])(background(?:-color)?|color)\s*:\s*([^;}]+)",
                    css):
                kind = "background" if prop.startswith("background") else "color"
                for h in re.findall(r"#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3}(?![0-9a-fA-F])", val):
                    if (h.lower(), kind) in ALLOWED:
                        seen.add((h.lower(), kind))
        self.assertEqual(seen, ALLOWED)


class InlineStyleLiteralTests(unittest.TestCase):
    def test_no_dark_structural_literals_in_static_inline_styles(self):
        offenders = []
        for path in VIEWS:
            markup = path.read_text(encoding="utf-8")
            markup = re.sub(r"<script[^>]*>.*?</script>", "", markup, flags=re.S)
            markup = re.sub(r"<style[^>]*>.*?</style>", "", markup, flags=re.S)
            for style in re.findall(r'style="([^"]*)"', markup):
                for prop, val in re.findall(
                        r"(?<![-\w])(background(?:-color)?|color)\s*:\s*([^;]+)",
                        style):
                    kind = ("background" if prop.startswith("background")
                            else "color")
                    for h in re.findall(
                            r"#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3}(?![0-9a-fA-F])",
                            val):
                        if (_lum(h) < 0.25
                                and (h.lower(), kind) not in INLINE_ALLOWED):
                            offenders.append(
                                f"{path.name}: inline {prop}: {h}")
        self.assertEqual(offenders, [])


class BorderLiteralTests(unittest.TestCase):
    def _border_hexes(self):
        found = {}
        sources = [(p, _own_css(p.read_text(encoding="utf-8"))) for p in VIEWS]
        sources.append((LAYOUT_CSS, LAYOUT_CSS.read_text(encoding="utf-8")))
        for path, css in sources:
            for prop, val in re.findall(
                    r"(?<![-\w])(border[a-z-]*|outline|box-shadow)\s*:\s*([^;}]+)",
                    css):
                for h in re.findall(
                        r"#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3}(?![0-9a-fA-F])", val):
                    found.setdefault(h.lower(), set()).add(path.name)
        return found

    def test_border_literals_are_tokens_or_allowlisted(self):
        found = self._border_hexes()
        offenders = {h: sorted(v) for h, v in found.items()
                     if h not in BORDER_ALLOWED}
        self.assertEqual(offenders, {})

    def test_border_allowlist_is_not_stale(self):
        found = self._border_hexes()
        self.assertEqual(BORDER_ALLOWED - set(found), set())


if __name__ == "__main__":
    unittest.main()
