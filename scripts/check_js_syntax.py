"""Syntax-check every inline <script> block in the shipped HTML (Round 76).

The app ships ~294 KB of inline JavaScript with no other runnable
verification: there is no package.json/lint setup, and the Playwright .cjs
suite needs Chromium. This gate extracts each inline script block from the
six HTML views and parses it with `node --check`, plus the one standalone
script (publication_guard.js). It catches syntax errors only — behaviour
still needs the browser suites — but a broken guard function or a typo'd
brace previously shipped silently.

    python scripts/check_js_syntax.py

Exit code 0 = all blocks parse. Requires `node` on PATH (present on
GitHub-hosted runners and any dev machine with Node installed).
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "application" / "engine"
HTML_FILES = sorted(ENGINE.glob("*.html")) + [ROOT / "application" / "trade_setup.html"]
JS_FILES = [ENGINE / "publication_guard.js", ENGINE / "theme_shared.js",
            ENGINE / "backtest_shared.js"]
SCRIPT_RE = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.DOTALL | re.IGNORECASE)


def blocks_for(path: Path):
    text = path.read_text(encoding="utf-8")
    return [m.group(1) for m in SCRIPT_RE.finditer(text) if m.group(1).strip()]


def main() -> int:
    node = shutil.which("node")
    if not node:
        print("node not found on PATH — the JS syntax gate cannot run.")
        return 1
    failures = []
    checked = 0
    with tempfile.TemporaryDirectory() as tmp:
        jobs = []
        for path in HTML_FILES:
            for index, block in enumerate(blocks_for(path)):
                target = Path(tmp) / f"{path.stem}_{index}.js"
                target.write_text(block, encoding="utf-8")
                jobs.append((f"{path.name} block {index}", target))
        for path in JS_FILES:
            jobs.append((path.name, path))
        for label, target in jobs:
            result = subprocess.run([node, "--check", str(target)],
                                    capture_output=True, text=True)
            checked += 1
            if result.returncode != 0:
                failures.append(f"{label}: {result.stderr.strip().splitlines()[-1] if result.stderr.strip() else 'parse error'}")
    if failures:
        print("JS syntax failures:")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print(f"JS syntax OK: {checked} script blocks/files parsed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
