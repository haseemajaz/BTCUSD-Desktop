"""Round 84 Bundle 1: dead :root archaeology guard.

Every served view carried pre-sync legacy :root blocks (dashboard's
--bg0:#04060e at the top of the file, market_terminal's #23d6a2
palette, …) whose definitions were all shadowed by the synced
shared.css block later in the cascade — inert, but a trap: editing
the first :root in the file changed nothing, and the dead values
disagreed with the live system. Round 84 removed them after a cascade
proof (removal changed zero winners in either theme). This guard
keeps them from coming back:

- no :root / :root.light variable block may exist in a served view
  outside the synced style regions (shared-design-tokens /
  desktop-comfort-layout);
- each view's cascade winners, computed in file order, equal
  shared.css's values for every token shared.css defines, in both
  themes.

trade_setup.html is a standalone document with its own token block
by design (Round 80) and is out of scope here.
"""
import re
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
VIEWS = ("dashboard.html", "backtest.html", "radar.html",
         "workspace.html", "market_terminal.html")
REGION = re.compile(
    r'<style id="(?:shared-design-tokens|desktop-comfort-layout)"'
    r'[^>]*>.*?</style>', re.S)
BLOCK = re.compile(r'(:root(?:\.light)?)\s*\{([^}]*)\}')
DECL = re.compile(r'(--[\w-]+)\s*:\s*([^;]+);')


def blocks(text):
    return [(m.group(1), dict(DECL.findall(m.group(2))))
            for m in BLOCK.finditer(text)]


def winners(block_list):
    dark, light = {}, {}
    for kind, vars_ in block_list:
        if kind == ":root":
            dark.update(vars_)
            light.update(vars_)
        else:
            light.update(vars_)
    return dark, light


class DeadRootTests(unittest.TestCase):
    def test_no_root_blocks_outside_synced_regions(self):
        for name in VIEWS:
            text = (ENGINE / name).read_text()
            stripped = REGION.sub("", text)
            found = BLOCK.findall(stripped)
            self.assertEqual(found, [], f"{name}: {found}")

    def test_cascade_winners_match_shared_css(self):
        shared = (ENGINE / "shared.css").read_text()
        want_dark, want_light = winners(blocks(shared))
        for name in VIEWS:
            dark, light = winners(blocks((ENGINE / name).read_text()))
            for token, value in want_dark.items():
                self.assertEqual(dark.get(token), value,
                                 f"{name} dark {token}")
            for token, value in want_light.items():
                self.assertEqual(light.get(token), value,
                                 f"{name} light {token}")


if __name__ == "__main__":
    unittest.main()
