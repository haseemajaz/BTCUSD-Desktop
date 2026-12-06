"""Round 85 Bundle 1 guard: shared scroll + selection surfaces.

::selection existed nowhere and scrollbar styling lived only in
dashboard (per-panel rules); the other views scrolled with OS-default
bars against the dark UI. Round 85 adds token-driven rules to
shared.css — page scrollbar colour, webkit thumb/track, and selection
— which sync propagates to every view. Per-panel ID-selector rules
(dashboard's 2px panels, the hidden #sbar bar) outrank the shared
pseudo-element rules and are untouched. The market_terminal canvas
and PNG snapshot also use the --font-ui stack now, not bare Arial.
"""
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
VIEWS = ("dashboard.html", "backtest.html", "radar.html",
         "workspace.html", "market_terminal.html")


class SurfaceTests(unittest.TestCase):
    def test_shared_css_carries_the_rules(self):
        css = (ENGINE / "shared.css").read_text()
        for needle in ("html{scrollbar-color:var(--bdr2) transparent}",
                       "::-webkit-scrollbar{width:10px;height:10px}",
                       "::-webkit-scrollbar-thumb{background:var(--bdr2)",
                       "::selection{background:var(--blue);"
                       "color:var(--on-accent)}"):
            self.assertIn(needle, css)

    def test_rules_reach_every_view_via_sync(self):
        for name in VIEWS:
            text = (ENGINE / name).read_text()
            self.assertIn("::selection{background:var(--blue)", text,
                          name)
            self.assertIn("::-webkit-scrollbar-thumb", text, name)

    def test_dashboard_panel_rules_still_win(self):
        # The ID-selector panel rules must still be present (higher
        # specificity than the shared pseudo-element rules).
        text = (ENGINE / "dashboard.html").read_text()
        self.assertIn("#sigwrap::-webkit-scrollbar{width:2px}", text)
        self.assertIn("#sbar::-webkit-scrollbar{display:none}", text)

    def test_terminal_canvas_uses_ui_font_stack(self):
        text = (ENGINE / "market_terminal.html").read_text()
        self.assertNotIn("px Arial'", text)
        self.assertNotIn('px Arial"', text)
        self.assertIn('Inter,"Segoe UI",system-ui,Arial,sans-serif',
                      text)


if __name__ == "__main__":
    unittest.main()
