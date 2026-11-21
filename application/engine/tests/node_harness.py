"""Shared Node harness for the page-JavaScript regression tests.

Round 77: test_v3_9_49 and test_v3_9_80 (and several round suites) each
carried a private copy of the same two mechanics — extract a named
function from a page's text and run a script under `node -e`. They
live here once. Extraction is brace-balanced, which covers both the
multi-line bodies and complete one-line functions (e.g. btCol) the
older per-file variants special-cased.
"""
from __future__ import annotations

import re
import subprocess


def extract_function(text: str, name: str) -> str:
    """Return the full source of `function name(...)` from page text."""
    m = re.search(r"^function " + re.escape(name) + r"\(", text, re.M)
    if not m:
        raise AssertionError(f"function {name} not found")
    i = text.index("{", m.start())
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[m.start():j + 1]
    raise AssertionError(f"unbalanced braces in {name}")


def run_node(script: str, timeout: int = 10) -> subprocess.CompletedProcess:
    return subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=timeout)
