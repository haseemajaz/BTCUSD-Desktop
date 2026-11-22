"""Round 79 Bundle 4: aria parity for radar + backtest.

The Round 79 audit found the aria surface uneven (radar 12,
backtest 23 attributes vs terminal 162). Recon showed the static
markup is actually clean — named buttons, labelled canvases,
scoped table headers, live status regions — so the pass is the
two genuine gaps:

- backtest's progress indicator was a styled div: it now carries
  role="progressbar" with aria-valuenow kept in sync by
  updateProgress (the same function that sets the visual width).
- radar's scan stamp was inert text: as role="status" it now
  announces each manual refresh's completion.
"""
import re
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
BACKTEST = (ENGINE / "backtest.html").read_text(encoding="utf-8")
RADAR = (ENGINE / "radar.html").read_text(encoding="utf-8")


class AriaParityTests(unittest.TestCase):
    def test_backtest_progressbar_role_and_sync(self):
        self.assertIn('id="prog-track" role="progressbar"', BACKTEST)
        self.assertIn('aria-valuemin="0"', BACKTEST)
        self.assertIn('aria-valuemax="100"', BACKTEST)
        self.assertIn("getElementById('prog-track').setAttribute("
                      "'aria-valuenow',String(pct))", BACKTEST)

    def test_radar_stamp_is_a_status(self):
        self.assertIn('<span id="stamp" role="status" aria-live="polite">',
                      RADAR)

    def test_no_unnamed_buttons_in_either_page(self):
        for text in (BACKTEST, RADAR):
            markup = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.S)
            markup = re.sub(r"<style[^>]*>.*?</style>", "", markup, flags=re.S)
            for attrs, inner in re.findall(
                    r"<button\b([^>]*)>(.*?)</button>", markup, re.S):
                label = re.sub(r"<[^>]+>", "", inner).strip()
                self.assertTrue(
                    label or "aria-label" in attrs,
                    f"unnamed button: {attrs[:60]}")


if __name__ == "__main__":
    unittest.main()
