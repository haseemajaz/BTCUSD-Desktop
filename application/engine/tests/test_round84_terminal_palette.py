"""Round 84 Bundle 5: market_terminal palette single-source.

Before: themeColor() carried a hand-maintained dark->light dictionary
(14 pairs) duplicating the --chart-* tokens, and drawZones passed raw
hexes. The dictionary's light half could drift from shared.css
silently. After: the tokens are the only presentation values;
THEME_COLOR_TOKENS maps each stored-data colour key (drawings persist
the dark hex) to its token, and themeColor() reads the active theme's
computed value. This test drives the real themeColor() in node with a
getComputedStyle stub fed from shared.css itself, in both themes,
and pins the mapping to the old dictionary's outputs exactly.

Also pinned: the cascade winners for --chart-up/--chart-down are the
terminal values (#23d6a2/#096647) — Round 83's duplicate definitions
(#00e096/#ff3355, shadowed by the Round 77 terminal block later in
each :root) were removed in this bundle with zero winner change.
"""
import re
import unittest
from pathlib import Path

from tests.node_harness import extract_function, run_node

ENGINE = Path(__file__).resolve().parent.parent

OLD_DICT = {
    "#23d6a2": "#096647", "#ff5c75": "#b52c45", "#45d5f5": "#12677c",
    "#f2b84b": "#85530c", "#a78bfa": "#7146a7", "#e5e7eb": "#455468",
    "#72bc8f": "#25613e", "#5e9fe8": "#255eaa", "#de9255": "#914613",
    "#bf8eda": "#7146a7", "#4fb9c9": "#12677c", "#eac26b": "#85530c",
    "#42b7ff": "#1767a6", "#ff6aa2": "#a52e67",
}


def theme_tokens():
    css = (ENGINE / "shared.css").read_text()
    dark = dict(re.findall(
        r"(--chart-[\w-]+)\s*:\s*(#[0-9a-fA-F]{6})",
        re.search(r":root\s*\{(.*?)\n\}", css, re.S).group(1)))
    light_block = re.search(r":root\.light\s*\{(.*?)\n\}", css, re.S)
    light = dict(re.findall(
        r"(--chart-[\w-]+)\s*:\s*(#[0-9a-fA-F]{6})", light_block.group(1)))
    # Later :root blocks in shared.css override earlier ones: apply
    # every block in order for a truthful winner map.
    for block in re.finditer(r":root\s*\{(.*?)\n\}", css, re.S):
        dark.update(dict(re.findall(
            r"(--chart-[\w-]+)\s*:\s*(#[0-9a-fA-F]{6})", block.group(1))))
    for block in re.finditer(r":root\.light\s*\{(.*?)\n\}", css, re.S):
        light.update(dict(re.findall(
            r"(--chart-[\w-]+)\s*:\s*(#[0-9a-fA-F]{6})", block.group(1))))
    return dark, light


class ThemeColorNodeTests(unittest.TestCase):
    def run_theme_color(self, tokens):
        html = (ENGINE / "market_terminal.html").read_text()
        fn = extract_function(html, "themeColor")
        table = re.search(r"const THEME_COLOR_TOKENS=\{[^}]*\};",
                          html).group(0)
        token_js = "{" + ",".join(
            f"'{k}':'{v}'" for k, v in tokens.items()) + "}"
        keys = ",".join(f"'{k}'" for k in OLD_DICT)
        script = (
            f"const TOKENS={token_js};\n"
            "globalThis.getComputedStyle=()=>({getPropertyValue:"
            "(k)=>({trim:()=>TOKENS[k]||''})});\n"
            "globalThis.document={documentElement:{classList:"
            "{contains:()=>false}}};\n"
            f"{table}\n{fn}\n"
            f"const keys=[{keys}];\n"
            "console.log(JSON.stringify(keys.map(k=>themeColor(k))))\n"
            "console.log(themeColor('#123456'))\n")
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        import json
        lines = result.stdout.strip().splitlines()
        return json.loads(lines[0]), lines[1]

    def test_dark_theme_is_identity(self):
        dark, _ = theme_tokens()
        mapped, passthrough = self.run_theme_color(dark)
        self.assertEqual(mapped, list(OLD_DICT.keys()))
        self.assertEqual(passthrough, "#123456")

    def test_light_theme_matches_old_dictionary(self):
        _, light = theme_tokens()
        mapped, _ = self.run_theme_color(light)
        self.assertEqual(mapped, list(OLD_DICT.values()))

    def test_chart_up_down_winners_are_terminal_values(self):
        dark, light = theme_tokens()
        self.assertEqual(dark["--chart-up"], "#23d6a2")
        self.assertEqual(dark["--chart-down"], "#ff5c75")
        self.assertEqual(light["--chart-up"], "#096647")
        self.assertEqual(light["--chart-down"], "#b52c45")
        self.assertEqual(dark["--chart-trigger"], "#42b7ff")
        self.assertEqual(light["--chart-pink"], "#a52e67")


if __name__ == "__main__":
    unittest.main()
