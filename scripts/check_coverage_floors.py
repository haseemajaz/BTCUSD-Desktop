#!/usr/bin/env python3
"""Per-file coverage floors for core modules (Round 78).

The Round 77 ratchet was a single aggregate floor (75%), and the
Round 78 audit showed what that hides: patterns.py — the detector
core imported by 11 production modules — sat at 14% under a 79%
aggregate. This check reads `coverage json` output and fails when a
listed core module drops below its floor, so the aggregate can no
longer dilute a core regression. Floors sit a few points under the
values measured when the floors were set (Round 78: patterns 64%,
scanner 64%, mtf_engine 55%, playbook_strategies 56%, server 85%).
Round 79 Bundle 2 covered the strategists (mtf_engine 100%,
playbook_strategies 99% from the new tranche alone), so their
floors rise to 90. Round 80 Bundle 3 covered the scanner's own
loop and CLI (scanner.py 64% -> 88% full-suite), so its floor
rises to 70. Round 81 Bundle 3 covered the backtest core
(backtest.py 74% -> 96% full-suite via the detector-seam
tranche), so it joins the floors at 85.
Round 82 Bundle 1 covered the playbook detectors with
structured price paths (patterns.py 72% -> 93% full-suite), so
its floor rises to 70. Round 82 Bundle 2 closed the sub-80
club: alerts.py (76%) and asian_studies.py (73%) join the
floors at 70.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

FLOORS = {
    "patterns.py": 70.0,
    "scanner.py": 70.0,
    "mtf_engine.py": 90.0,
    "playbook_strategies.py": 90.0,
    "server.py": 85.0,  # Round 83: raised from 80 after the confluence-
                        # helper + route-arm tranche (85.3% at the R82
                        # baseline with those arms unhit).
    "backtest.py": 85.0,
    "alerts.py": 70.0,
    "asian_studies.py": 70.0,
    # Round 83: trade_radar.py (69.6% at the Round 82 baseline, the last
    # sub-80 engine module) joins at 70 after its scan-branch tranche
    # (98% with the radar test files alone).
    "trade_radar.py": 70.0,
    # Round 91: the opt-in webhook channel joins at 70 (its
    # URL/redirect/throttle matrix is unit-tested).
    "webhook_alerts.py": 70.0,
    "journal_insights.py": 70.0,
    # Round 93: alert visibility + backtest run history join at 70.
    "alert_visibility.py": 70.0,
    "backtest_history.py": 70.0,
}


def violations(data: dict, floors: dict = FLOORS) -> list[str]:
    files = data.get("files", {})
    by_name = {}
    for path, info in files.items():
        by_name[Path(path).name] = info.get("summary", {}).get(
            "percent_covered", 0.0)
    out = []
    for name, floor in floors.items():
        if name not in by_name:
            out.append(f"{name}: missing from coverage data")
        elif by_name[name] < floor:
            out.append(f"{name}: {by_name[name]:.1f}% < floor {floor:.0f}%")
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: check_coverage_floors.py <coverage.json>")
        return 2
    data = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    bad = violations(data)
    if bad:
        print("Coverage floor violations:")
        for line in bad:
            print("  " + line)
            if os.environ.get("GITHUB_ACTIONS"):
                # Surface the violation as a check annotation so it is
                # visible without downloading the job log.
                print(f"::error::Coverage floor violation: {line}")
        return 1
    print("Coverage floors OK: " + ", ".join(
        f"{k} >= {v:.0f}%" for k, v in FLOORS.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
