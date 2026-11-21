"""Round 78 Bundle 5: breakpoint consolidation guard.

The audit counted 33 distinct @media width values across the views
(one-off widths like 350/380/440/520/640/680/850/1180 used once).
Bundle 5 snapped every width to the canonical scale documented in
shared_layout.css (each snap <= 60px, complementary min/max pairs
preserved via the scale+1 partners). This test fails if a new
off-scale width appears in any view.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
APP = ENGINE.parent

SCALE = {360, 480, 560, 650, 720, 760, 800, 900, 980, 1050, 1200,
         1279, 1390, 1600}
ALLOWED = SCALE | {w + 1 for w in SCALE}

VIEWS = [ENGINE / "dashboard.html", ENGINE / "backtest.html",
         ENGINE / "radar.html", ENGINE / "workspace.html",
         ENGINE / "market_terminal.html", APP / "trade_setup.html",
         ENGINE / "shared_layout.css", ENGINE / "shared.css"]


class BreakpointScaleTests(unittest.TestCase):
    def test_all_media_widths_on_scale(self):
        offenders = []
        for path in VIEWS:
            text = path.read_text(encoding="utf-8")
            for query in re.findall(r"@media\s*([^{]+)\{", text):
                for w in re.findall(r"(?:max|min)-width:\s*(\d+)px", query):
                    if int(w) not in ALLOWED:
                        offenders.append(f"{path.name}: {w}px in '@media{query.strip()}'")
        self.assertEqual(offenders, [])

    def test_scale_documented_in_shared_layout(self):
        layout = (ENGINE / "shared_layout.css").read_text(encoding="utf-8")
        self.assertIn("canonical breakpoint scale", layout)


if __name__ == "__main__":
    unittest.main()
