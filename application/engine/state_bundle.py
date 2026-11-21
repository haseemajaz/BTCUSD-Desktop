"""Verified export/import of the application's persistent state (Round 76).

Before Round 76 the only verified backup covered scanner.db; an upgrade
meant hand-copying five artifacts from three directories (four SQLite
stores, the audit chain, the DEMO risk anchors and the execution journal),
and a partial copy failed closed but user-hostile. A state bundle is one
ZIP with a hash manifest:

  * SQLite stores are captured through the SQLite backup API, so a bundle
    is consistent even if taken while the app is running.
  * verify_bundle() re-hashes every entry and quick-checks every store.
  * import_bundle() verifies first and REFUSES to overwrite any existing
    state file — it is a fresh-install / empty-state restore vehicle,
    never a merge. The caller deletes or moves state explicitly if a
    replacement is really intended.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from _version import __version__ as APP_VERSION

try:
    from _build import BUILD_LABEL
except ImportError:  # pragma: no cover
    BUILD_LABEL = "dev"

FORMAT = 1
MANIFEST_NAME = "bundle_manifest.json"

# arcname -> (location key, filename pattern, kind)
_ARTIFACTS = (
    ("scanner.db", "data", "scanner.db", "sqlite"),
    ("super_agent.db", "data", "super_agent.db", "sqlite"),
    ("paper-auto.sqlite3", "data", "paper-auto.sqlite3", "sqlite"),
    ("audit_events.jsonl", "data", "audit_events.jsonl", "file"),
    ("demo-execution.sqlite3", "runtime", "trading/demo-execution.sqlite3", "sqlite"),
)
_RISK_ANCHOR_GLOB = "trading/demo-risk-*.json"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sqlite_snapshot_bytes(path: Path) -> bytes:
    """Consistent copy of a SQLite database via the backup API."""
    with tempfile.TemporaryDirectory() as td:
        snap = Path(td) / "snap.sqlite3"
        src = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            dst = sqlite3.connect(snap)
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        return snap.read_bytes()


def _quick_check_bytes(data: bytes) -> bool:
    with tempfile.TemporaryDirectory() as td:
        probe = Path(td) / "probe.sqlite3"
        probe.write_bytes(data)
        with closing(sqlite3.connect(
                probe.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            return conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"


def _sources(data_dir: Path, runtime_dir: Path):
    bases = {"data": Path(data_dir), "runtime": Path(runtime_dir)}
    found = []
    for arcname, base_key, rel, kind in _ARTIFACTS:
        path = bases[base_key] / rel
        if path.is_file():
            found.append((arcname, path, kind))
    trading = bases["runtime"]
    for path in sorted(trading.glob(_RISK_ANCHOR_GLOB)):
        found.append((f"trading/{path.name}", path, "file"))
    return found


def export_bundle(dest, *, data_dir, runtime_dir) -> dict:
    """Write a verified state bundle ZIP; return its manifest dict."""
    dest = Path(dest)
    entries = []
    payloads = []
    for arcname, path, kind in _sources(data_dir, runtime_dir):
        data = _sqlite_snapshot_bytes(path) if kind == "sqlite" else path.read_bytes()
        entries.append({"name": arcname, "kind": kind,
                        "sha256": _sha256(data), "bytes": len(data)})
        payloads.append((arcname, data))
    manifest = {
        "format": FORMAT,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "app_version": APP_VERSION,
        "build": BUILD_LABEL,
        "entries": entries,
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        for arcname, data in payloads:
            zf.writestr(arcname, data)
        zf.writestr(MANIFEST_NAME, json.dumps(manifest, indent=2))
    return manifest


def verify_bundle(path) -> dict:
    """Re-hash every entry and quick-check every SQLite store."""
    failures = []
    try:
        with zipfile.ZipFile(path) as zf:
            names = set(zf.namelist())
            if MANIFEST_NAME not in names:
                return {"ok": False, "failures": ["bundle manifest missing"]}
            manifest = json.loads(zf.read(MANIFEST_NAME))
            checked = 0
            for entry in manifest.get("entries", []):
                name = entry["name"]
                if name not in names:
                    failures.append(f"{name}: missing from bundle")
                    continue
                data = zf.read(name)
                if len(data) != entry["bytes"] or _sha256(data) != entry["sha256"]:
                    failures.append(f"{name}: hash/size mismatch")
                    continue
                if entry["kind"] == "sqlite" and not _quick_check_bytes(data):
                    failures.append(f"{name}: SQLite quick_check failed")
                    continue
                checked += 1
            return {"ok": not failures, "checked": checked,
                    "failures": failures, "manifest": manifest}
    except (OSError, zipfile.BadZipFile, ValueError, KeyError) as exc:
        return {"ok": False, "failures": [f"unreadable bundle: {exc}"]}


def _target_for(arcname: str, data_dir: Path, runtime_dir: Path) -> Path:
    for name, base_key, rel, _kind in _ARTIFACTS:
        if arcname == name:
            return (data_dir if base_key == "data" else runtime_dir) / rel
    if arcname.startswith("trading/demo-risk-") and arcname.endswith(".json"):
        return runtime_dir / arcname
    raise ValueError(f"Unknown bundle entry: {arcname}")


def import_bundle(path, *, data_dir, runtime_dir) -> dict:
    """Restore a bundle into EMPTY state locations; refuse any overwrite."""
    result = verify_bundle(path)
    if not result["ok"]:
        raise ValueError(f"Bundle failed verification: {result['failures']}")
    data_dir, runtime_dir = Path(data_dir), Path(runtime_dir)
    targets = {}
    conflicts = []
    for entry in result["manifest"]["entries"]:
        target = _target_for(entry["name"], data_dir, runtime_dir)
        targets[entry["name"]] = target
        if target.exists():
            conflicts.append(str(target))
    if conflicts:
        raise FileExistsError(
            "Refusing to overwrite existing state: " + ", ".join(conflicts))
    imported = []
    with zipfile.ZipFile(path) as zf:
        for name, target in targets.items():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(zf.read(name))
            imported.append(name)
    return {"imported": imported}
