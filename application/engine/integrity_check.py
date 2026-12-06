"""Offline integrity checks for a packaged BTCUSD Super Agent installation."""

from __future__ import annotations

import hashlib
import fnmatch
import stat
from contextlib import closing
import re
import sqlite3
from pathlib import Path

from audit_log import AuditLogger
from runtime_utils import PROJECT_DIR, strict_json_read


def verify_manifest(root=PROJECT_DIR, manifest_name="MANIFEST_SHA256.txt"):
    checked = 0
    try:
        root = Path(root).resolve()
        manifest = root / manifest_name
        if not manifest.exists():
            return {"ok": False, "error": "Manifest is missing", "checked": 0}
        seen = set()
        for line_number, line in enumerate(manifest.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                expected, relative = line.split("  ", 1)
            except ValueError:
                return {"ok": False, "error": f"Malformed manifest line {line_number}",
                        "checked": checked}
            if not re.fullmatch(r"[0-9a-f]{64}", expected):
                return {"ok": False, "error": f"Invalid SHA-256 on line {line_number}",
                        "checked": checked}
            if relative in seen:
                return {"ok": False, "error": f"Duplicate manifest path: {relative}",
                        "checked": checked}
            seen.add(relative)
            candidate = Path(relative)
            if candidate.is_absolute() or ".." in candidate.parts:
                return {"ok": False, "error": f"Unsafe manifest path: {relative}",
                        "checked": checked}
            path = (root / candidate).resolve()
            try:
                path.relative_to(root)
            except ValueError:
                return {"ok": False, "error": f"Manifest path escapes package: {relative}",
                        "checked": checked}
            if not path.is_file():
                return {"ok": False, "error": f"Missing packaged file: {relative}",
                        "checked": checked}
            observed = hashlib.sha256(path.read_bytes()).hexdigest()
            if observed != expected:
                return {"ok": False, "error": f"Checksum mismatch: {relative}",
                        "checked": checked}
            checked += 1
        if checked == 0:
            return {"ok": False, "error": "Manifest contains no file entries", "checked": 0}
        return {"ok": True, "checked": checked}
    except (OSError, UnicodeError, ValueError, TypeError) as exc:
        return {"ok": False, "checked": checked, "error": f"Manifest verification failed: {exc}"}


def verify_sqlite(path):
    try:
        path = Path(path)
        if not path.exists():
            if path.is_symlink():
                raise ValueError("Database path is a broken symbolic link")
            # exists() can hide ENOTDIR and some OS access failures. Only an
            # actual missing path is an optional, not-yet-created database.
            try:
                path.stat()
            except FileNotFoundError:
                return {"ok": True, "skipped": True,
                        "message": f"{path.name} not created yet"}
        if not stat.S_ISREG(path.stat().st_mode):
            raise ValueError("Database path is not a regular file")
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", timeout=10, uri=True)) as conn:
            result = conn.execute("PRAGMA quick_check").fetchone()[0]
        return {"ok": result == "ok", "result": result}
    except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
        return {"ok": False, "error": str(exc)}


def verify_runtime_json(data_dir):
    checked = 0
    failures = []
    try:
        data_dir = Path(data_dir)
        try:
            info = data_dir.stat()
        except FileNotFoundError:
            if data_dir.is_symlink():
                raise ValueError("Runtime data path is a broken symbolic link") from None
            return {"ok": True, "checked": 0, "failures": []}
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("Runtime data path is not a directory")
        # glob() suppresses enumeration errors on supported Python versions.
        # Enumerate explicitly so an unreadable/disappearing directory cannot
        # be mistaken for an empty, successfully checked runtime directory.
        paths = sorted(path for path in data_dir.iterdir()
                       if fnmatch.fnmatch(path.name, "latest_*.json"))
    except (OSError, ValueError, TypeError) as exc:
        return {"ok": False, "checked": 0,
                "failures": [f"Runtime JSON enumeration failed: {exc}"]}
    for path in paths:
        try:
            strict_json_read(path)
            checked += 1
        except (OSError, ValueError) as exc:
            failures.append(f"{path.name}: {exc}")
    return {"ok": not failures, "checked": checked, "failures": failures}


def _diagnostic(check):
    """Contain expected filesystem/data faults, not interrupts or code bugs."""
    try:
        return check()
    except (OSError, ValueError, TypeError, sqlite3.Error) as exc:
        return {"ok": False, "error": str(exc)}


def _verify_app_manifest(engine_root):
    """Repo-root manifest covering the application layer (Round 76).

    The engine manifest never covered the launcher, desktop shell or the
    auto-trader module. The builder now writes a second manifest at the
    package root; trees that predate it simply skip this check.
    """
    repo_root = engine_root.parent.parent
    if not (repo_root / "MANIFEST_SHA256.txt").is_file():
        return {"ok": True, "skipped": True,
                "message": "application manifest not present in this tree"}
    return verify_manifest(repo_root)


def run_all(root=PROJECT_DIR):
    root = Path(root)
    checks = {
        "release_manifest": _diagnostic(lambda: verify_manifest(root)),
        "application_manifest": _diagnostic(lambda: _verify_app_manifest(root)),
        "scanner_database": _diagnostic(lambda: verify_sqlite(root / "data" / "scanner.db")),
        "research_ledger": _diagnostic(lambda: verify_sqlite(root / "data" / "super_agent.db")),
        # Round 76: the paper book and the DEMO execution journal were not
        # checked at all — the journal is the most safety-relevant store in
        # the product and previously only self-checked at arm time.
        "paper_database": _diagnostic(lambda: verify_sqlite(root / "data" / "paper-auto.sqlite3")),
        "execution_journal": _diagnostic(lambda: verify_sqlite(
            root.parent.parent / ".runtime" / "trading" / "demo-execution.sqlite3")),
        "runtime_json": _diagnostic(lambda: verify_runtime_json(root / "data")),
        "audit_chain": _diagnostic(lambda: AuditLogger(root / "data" / "audit_events.jsonl").verify_chain()),
    }
    return {"ok": all(item.get("ok") for item in checks.values()), "checks": checks}


def main():
    result = run_all()
    print("BTCUSD Super Agent — Offline Integrity Check")
    print("=" * 48)
    for name, item in result["checks"].items():
        label = 'SKIP' if item.get('skipped') else ('PASS' if item.get('ok') else 'FAIL')
        print(f"{label}  {name}: {item}")
    print("=" * 48)
    print("PASS — listed checks passed; skipped files and unlisted state are not verified"
          if result["ok"] else
          "FAIL — review the failed check before relying on research output")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())