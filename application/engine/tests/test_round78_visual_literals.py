"""Round 78 Bundle 4: light mode, pixel-complete.

The Round 78 audit counted 174 dark-literal structural declarations
(background / text colour with luminance < 0.25) in view-owned CSS —
they painted dark regardless of theme, so Round 77's light theme was
token-deep only. Bundle 4 mapped them to tokens by role. This test
re-runs the audit's measurement and requires every remaining dark
literal to be on the explicit allowlist:

- #000 as text colour: black text on accent fills (buy/watch
  badges) — retired in Round 80 Bundle 1, which moved those
  badges to var(--on-accent) (better in both themes).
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

Round 80 Bundle 1 extends it to text colour itself: the Round 80
audit classified every hex `color:` in page CSS against its
effective background and found ~59 declarations at 1.0-1.7:1 in
light mode with no :root.light override (the nav family that
shared.css overrides was the only rescued group). All are now
tokens (--text/--muted/--muted2/--blue/--amber/--green, and
--on-accent for text on chromatic fills). COLOR_ALLOWED keeps
the one theme-invariant pair: #082536 text on the trade-setup
arm button's fixed bright-cyan fill.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
APP = ENGINE.parent

ALLOWED = {("#1676df", "background"), ("#082536", "color")}

INLINE_ALLOWED: set = set()

BORDER_ALLOWED = {"#8a7047", "#b37180", "#d1a15e", "#d6ac68"}
COLOR_ALLOWED = {"#082536"}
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
            for _prop, val in re.findall(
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


SHARED_CSS = ENGINE / "shared.css"


def _shared_component_css():
    """shared.css holds the token DEFINITIONS (legitimately hex,
    in the :root blocks) and component rules in one file. Round
    81: the colour guard covers the component rules - the
    .skip-link's #051018-on-cyan pairing (3.22:1 in light)
    survived three rounds in this blind spot."""
    css = SHARED_CSS.read_text(encoding="utf-8")
    return re.sub(r":root(?:\.light)?\s*\{[^{}]*\}", "", css)


class ColorLiteralTests(unittest.TestCase):
    def _color_hexes(self):
        found = {}
        sources = [(p, _own_css(p.read_text(encoding="utf-8"))) for p in VIEWS]
        sources.append((LAYOUT_CSS, LAYOUT_CSS.read_text(encoding="utf-8")))
        sources.append((SHARED_CSS, _shared_component_css()))
        for path, css in sources:
            for _sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
                cm = re.search(r"(?<![-\w])color\s*:\s*([^;]+)", body)
                if not cm:
                    continue
                for h in re.findall(
                        r"#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3}(?![0-9a-fA-F])",
                        cm.group(1)):
                    found.setdefault(h.lower(), set()).add(path.name)
        return found

    def test_color_literals_are_tokens_or_allowlisted(self):
        found = self._color_hexes()
        offenders = {h: sorted(v) for h, v in found.items()
                     if h not in COLOR_ALLOWED}
        self.assertEqual(offenders, {})

    def test_color_allowlist_is_not_stale(self):
        found = self._color_hexes()
        self.assertEqual(COLOR_ALLOWED - set(found), set())


FS_SCALE = {10, 11, 12, 13, 14, 15, 16, 18, 20, 22, 24, 26, 28, 30, 32, 36}


class FontSizeTests(unittest.TestCase):
    """Round 81 Bundle 4: typography was the last unsystematized
    visual family (7-17 distinct sizes per view). Every font
    size in view/shared CSS is now a var(--fs-*) step of the
    shared scale; the one-off sizes (17/19/21/23/25/34px) were
    folded to the nearest step within 2px. Round 82 Bundle 3
    converted the remaining inline style= attributes and JS
    template-string sizes in the views (dashboard 55, backtest
    1 - all already on-scale values) and extended this guard
    to them; JS chart-option fontSize properties remain
    outside its scope."""

    def _sources(self):
        sources = [(p, _own_css(p.read_text(encoding="utf-8"))) for p in VIEWS]
        sources.append((LAYOUT_CSS, LAYOUT_CSS.read_text(encoding="utf-8")))
        sources.append((SHARED_CSS, _shared_component_css()))
        return sources

    def test_no_literal_font_sizes(self):
        offenders = []
        for path, css in self._sources():
            for m in re.finditer(r"font-size\s*:\s*([0-9.]+px)", css):
                offenders.append((path.name, m.group(1)))
            for m in re.finditer(r"(?<![-\w])font\s*:[^;{}]*?([0-9.]+px)", css):
                offenders.append((path.name, "font:" + m.group(1)))
        self.assertEqual(offenders, [])

    def test_no_literal_font_sizes_inline_or_in_scripts(self):
        # Everything outside <style> blocks: markup style=
        # attributes and JS template strings.
        offenders = []
        for path in VIEWS:
            text = path.read_text(encoding="utf-8")
            body = re.sub(r"<style\b[^>]*>.*?</style>", "", text,
                          flags=re.S | re.I)
            for m in re.finditer(r"font-size\s*:\s*([0-9.]+px)", body):
                offenders.append((path.name, m.group(1)))
            for m in re.finditer(r"(?<![-\w])font\s*:[^;`\"']*?([0-9.]+px)",
                                 body):
                offenders.append((path.name, "font:" + m.group(1)))
        self.assertEqual(offenders, [])

    def test_scale_matches_definitions_and_none_stale(self):
        defined = {int(n) for n in re.findall(
            r"--fs-(\d+)\s*:", SHARED_CSS.read_text(encoding="utf-8"))}
        self.assertEqual(defined, FS_SCALE)
        used = set()
        for _path, css in self._sources():
            used |= {int(n) for n in re.findall(r"var\(--fs-(\d+)\)", css)}
        self.assertEqual(used, FS_SCALE)


if __name__ == "__main__":
    unittest.main()
