"""Redacted diagnostics bundle for support requests (Round 76).

One ZIP a user can hand over when asking for help: versions, the build
stamp, integrity-check results, a state-file inventory (names and sizes
only) and the app's log files with account identifiers scrubbed out.
Databases, journals, credentials and state contents are NEVER included.
"""
from __future__ import annotations

import json
import platform
import re
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from _version import __version__ as APP_VERSION

try:
    from _build import BUILD_LABEL
except ImportError:  # pragma: no cover
    BUILD_LABEL = "dev"

LOG_NAMES = ("desktop.log", "session.log", "session.1.log", "session.2.log",
             "launch.log", "setup.log")
STATE_NAMES = ("scanner.db", "super_agent.db", "paper-auto.sqlite3",
               "audit_events.jsonl", "webhook_deliveries.jsonl")

_SCRUBS = (
    # Round 77: the Round 76 set only handled the one legacy connect
    # line format. The forms below are the identifier shapes logs
    # actually contain; the regression tests pin each one.
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[redacted-email]"),
    (re.compile(r"(?i)([A-Z]:\\Users\\)[^\\/\s]+"), r"\1[redacted]"),
    (re.compile(r"#[0-9]{4,}"), "#[redacted]"),
    (re.compile(r"(?i)(login|account)\s*[:#=]?\s*[0-9]{4,}"), r"\1 [redacted]"),
    (re.compile(r"(?i)(balance|equity|margin)\s*[:=]?\s*[0-9][0-9.,]*"), r"\1 [redacted]"),
    (re.compile(r"(?i)(server)\s*[:= ]\s*[A-Za-z0-9._-]+(?: [A-Za-z0-9._-]+)?"),
     r"\1: [redacted]"),
    (re.compile(r"\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b"), "[redacted-ip]"),
)


def scrub_log_text(text: str) -> str:
    for pattern, replacement in _SCRUBS:
        text = pattern.sub(replacement, text)
    return text


def create_support_bundle(dest, *, engine_dir, runtime_dir, logs_dir) -> dict:
    """Write the bundle ZIP; return a summary of what went into it."""
    import integrity_check

    engine_dir, runtime_dir, logs_dir = Path(engine_dir), Path(runtime_dir), Path(logs_dir)
    data_dir = engine_dir / "data"
    inventory = []
    for name in STATE_NAMES:
        path = data_dir / name
        inventory.append({"name": name, "present": path.is_file(),
                          "bytes": path.stat().st_size if path.is_file() else 0})
    # Round 94: run history lives in the engine dir, not data/.
    # Inventory only (name/size/presence) — contents never included,
    # so no scrubbing surface is added.
    history = engine_dir / "backtest_run_history.json"
    inventory.append({"name": "backtest_run_history.json",
                      "present": history.is_file(),
                      "bytes": history.stat().st_size if history.is_file() else 0})
    journal = runtime_dir / "trading" / "demo-execution.sqlite3"
    inventory.append({"name": "demo-execution.sqlite3", "present": journal.is_file(),
                      "bytes": journal.stat().st_size if journal.is_file() else 0})
    diagnostics = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "app_version": APP_VERSION,
        "build": BUILD_LABEL,
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "integrity": integrity_check.run_all(engine_dir),
        "state_inventory": inventory,
        "not_included": ["databases and journals (contents)", "credentials",
                         "MT5 account identifiers (scrubbed from logs)"],
    }
    logs_included = []
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("diagnostics.json", json.dumps(diagnostics, indent=2, default=str))
        zf.writestr("README.txt",
                    "BTCUSD Desktop support bundle.\n"
                    "Contains versions, integrity results and scrubbed logs.\n"
                    "Contains NO databases, journals or credentials.\n")
        for name in LOG_NAMES:
            path = logs_dir / name
            if path.is_file():
                text = path.read_text(encoding="utf-8", errors="replace")
                zf.writestr(f"logs/{name}", scrub_log_text(text))
                logs_included.append(name)
    return {"diagnostics": diagnostics, "logs_included": logs_included}


def main(argv=None) -> int:
    """CLI (Round 77): python -m support_bundle DEST.zip"""
    import argparse

    engine_dir = Path(__file__).resolve().parent
    root = engine_dir.parents[1]
    parser = argparse.ArgumentParser(
        description="Write a redacted BTCUSD support bundle (no databases, "
                    "no credentials; log identifiers scrubbed).")
    parser.add_argument("dest")
    parser.add_argument("--logs-dir", default=str(root / ".runtime" / "logs"),
                        help="directory holding session/desktop logs "
                             "(default: .runtime/logs, where the desktop "
                             "shell writes them)")
    args = parser.parse_args(argv)
    summary = create_support_bundle(
        args.dest, engine_dir=engine_dir, runtime_dir=root / ".runtime",
        logs_dir=args.logs_dir)
    print(f"Wrote {args.dest}: logs included: {summary['logs_included']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
