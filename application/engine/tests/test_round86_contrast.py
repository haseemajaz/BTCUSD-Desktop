"""Round 86 Bundle 2: WCAG AA contrast guard + trade_setup rider.

The Round 86 audit measured every text-token pair in shared.css:
all pass WCAG AA (4.5:1) in both themes, but light-theme --muted2
on --bg passes at 4.61 — 0.11 of headroom. This guard recomputes
the ratios from the token definitions so a future palette tweak
cannot silently break AA. Only solid hex tokens are scored (rgba
tints composite over unknown backgrounds and are excluded by
design). Rider: the Round 85 surfaces guard now also covers
trade_setup.html, which receives the synced rules like every view.
"""
import re
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent

PAIRS = [("--text", "--bg"), ("--muted", "--bg"), ("--muted2", "--bg"),
         ("--text", "--panel"), ("--muted", "--panel"),
         ("--muted2", "--panel"), ("--blue", "--bg"),
         ("--green", "--bg"), ("--red", "--bg"), ("--amber", "--bg"),
         ("--on-accent", "--blue")]


def theme_tokens(css, selector):
    match = re.search(re.escape(selector) + r"\{([^}]*)\}", css)
    return dict(re.findall(r"(--[\w-]+):\s*([^;]+);", match.group(1)))


def luminance(hex_value):
    h = hex_value.strip().lstrip("#")
    if len(h) != 6:
        return None
    channels = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
              for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def ratio(fg, bg):
    la, lb = luminance(fg), luminance(bg)
    if la is None or lb is None:
        return None
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


class ContrastGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        css = (ENGINE / "shared.css").read_text()
        cls.themes = {"dark": theme_tokens(css, ":root"),
                      "light": theme_tokens(css, ":root.light")}

    def test_all_text_pairs_meet_aa_in_both_themes(self):
        for theme, tokens in self.themes.items():
            for fg, bg in PAIRS:
                value = ratio(tokens[fg], tokens[bg])
                self.assertIsNotNone(value, f"{theme} {fg}")
                self.assertGreaterEqual(
                    value, 4.5, f"{theme}: {fg} on {bg} = {value:.2f}")

    def test_tightest_pair_keeps_its_headroom(self):
        # Light --muted2 on --bg measured 4.61 at the Round 86 audit;
        # anything under 4.55 means the palette drifted toward AA's
        # edge even if it still technically passes.
        value = ratio(self.themes["light"]["--muted2"],
                      self.themes["light"]["--bg"])
        self.assertGreaterEqual(value, 4.55)


class TradeSetupSurfacesRiderTests(unittest.TestCase):
    def test_trade_setup_carries_the_shared_surfaces(self):
        text = (ENGINE.parent / "trade_setup.html").read_text()
        self.assertIn("::selection{background:var(--blue)", text)
        self.assertIn("::-webkit-scrollbar-thumb", text)


if __name__ == "__main__":
    unittest.main()
