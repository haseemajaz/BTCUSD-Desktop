"""Inline the shared design tokens into every HTML view (Round 74).

    py scripts/sync_design_tokens.py [--check]

Pages are served as single files (trade_setup.html is handed to WebView2
as raw HTML), so the canonical tokens in application/engine/shared.css
are inlined into each view inside a marked <style> block placed last in
<head>: token definitions there win over each view's historical :root
blocks, which is what unifies the palette without deleting the views'
own view-specific CSS. Chart Studio's :root.light theme has higher
specificity and still wins in light mode.

--check exits non-zero if any view is out of sync (used by tests/CI).
Idempotent: re-running replaces the marked block.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHARED = ROOT / "application" / "engine" / "shared.css"
VIEWS = [
    ROOT / "application" / "engine" / "workspace.html",
    ROOT / "application" / "engine" / "dashboard.html",
    ROOT / "application" / "engine" / "market_terminal.html",
    ROOT / "application" / "engine" / "radar.html",
    ROOT / "application" / "engine" / "backtest.html",
    ROOT / "application" / "trade_setup.html",
]
BEGIN = "/* SHARED-DESIGN-TOKENS:BEGIN — generated from application/engine/shared.css; do not edit here */"
END = "/* SHARED-DESIGN-TOKENS:END */"

# Round 76: the desktop comfort-layout block was byte-identical in the
# dashboard, terminal and radar views (8,409 chars x3). It now has a
# single source too — but it is NOT inlined into the other views: its
# selectors are page-specific IDs that don't exist there.
LAYOUT = ROOT / "application" / "engine" / "shared_layout.css"
LAYOUT_VIEWS = {"dashboard.html", "market_terminal.html", "radar.html"}


def block() -> str:
    css = SHARED.read_text(encoding="utf-8").strip()
    return f'<style id="shared-design-tokens">\n{BEGIN}\n{css}\n{END}\n</style>'


def synced(text: str) -> str:
    new_block = block()
    if BEGIN in text:
        start = text.index('<style id="shared-design-tokens">')
        end = text.index("</style>", text.index(END)) + len("</style>")
        return text[:start] + new_block + text[end:]
    if "</head>" not in text:
        raise ValueError("no </head> to insert the shared token block before")
    return text.replace("</head>", new_block + "\n</head>", 1)


def synced_layout(text: str, name: str) -> str:
    if name not in LAYOUT_VIEWS or 'id="desktop-comfort-layout"' not in text:
        return text
    css = LAYOUT.read_text(encoding="utf-8").strip()
    new_block = f'<style id="desktop-comfort-layout">\n{css}\n</style>'
    start = text.index('<style id="desktop-comfort-layout">')
    end = text.index("</style>", start) + len("</style>")
    return text[:start] + new_block + text[end:]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if any view is out of sync")
    args = parser.parse_args()

    stale = []
    for view in VIEWS:
        text = view.read_text(encoding="utf-8")
        updated = synced_layout(synced(text), view.name)
        if updated != text:
            stale.append(view.name)
            if not args.check:
                view.write_text(updated, encoding="utf-8")
    if stale:
        action = "out of sync" if args.check else "updated"
        print(f"{action}: {', '.join(stale)}")
        return 1 if args.check else 0
    print("All views in sync with shared.css + shared_layout.css.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
