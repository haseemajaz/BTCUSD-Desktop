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

Verification proves INTEGRITY (the payload matches the manifest that
travels with it), not AUTHENTICITY: the manifest lives inside the same
ZIP, so anyone can recompute it after modifying a payload. Treat a
bundle from someone else as untrusted data, and treat the bundle file
itself as sensitive as the MT5 account — it contains every store.

Round 77 corrections: the DEMO risk anchors are written by the
auto-trader into the DATA directory (auto_trader.py: state_path =
data_dir / demo-risk-<key>.json); Round 76 collected them from the
runtime directory and silently omitted them. Bundles now carry them as
bare `demo-risk-*.json` entries restored into the data directory;
Round 76's `trading/demo-risk-*.json` entries are still accepted on
import (restored under the runtime directory) for compatibility.
"""
from __future__ import annotations

import hashlib
import json
import os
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

# Round 77: decompression bounds, enforced from the ZIP directory
# BEFORE any payload is read into memory.
MAX_ENTRIES = 32
MAX_ENTRY_BYTES = 512 * 1024 * 1024
MAX_TOTAL_BYTES = 1024 * 1024 * 1024
MAX_COMPRESSION_RATIO = 100

# arcname -> (location key, filename pattern, kind)
_ARTIFACTS = (
    ("scanner.db", "data", "scanner.db", "sqlite"),
    ("super_agent.db", "data", "super_agent.db", "sqlite"),
    ("paper-auto.sqlite3", "data", "paper-auto.sqlite3", "sqlite"),
    ("audit_events.jsonl", "data", "audit_events.jsonl", "file"),
    # Round 94: Round 93 stores join the backup contract. Additive:
    # older bundles simply lack these entries and still import.
    ("webhook_deliveries.jsonl", "data", "webhook_deliveries.jsonl", "file"),
    ("backtest_run_history.json", "engine", "backtest_run_history.json", "file"),
    ("demo-execution.sqlite3", "runtime", "trading/demo-execution.sqlite3", "sqlite"),
)
def _kind_for(arcname):
    """Round 95: entry kind derived from the artifact table, never
    trusted from the bundle manifest — a scanner.db relabelled
    "file" in the manifest must still get its SQLite quick_check.
    Returns None for names the bundle format does not know."""
    for name, _base_key, _rel, kind in _ARTIFACTS:
        if arcname == name:
            return kind
    if isinstance(arcname, str) and "\\" not in arcname \
            and ".." not in arcname:
        if arcname.startswith("demo-risk-") and arcname.endswith(".json") \
                and "/" not in arcname:
            return "file"
        if arcname.startswith("trading/demo-risk-") \
                and arcname.endswith(".json") \
                and "/" not in arcname[len("trading/"):]:
            return "file"
    return None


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
            # Round 95: a garbage payload raises DatabaseError here
            # rather than returning a row — that is a failed check,
            # not a crashed verify.
            try:
                row = conn.execute("PRAGMA quick_check").fetchone()
            except sqlite3.Error:
                return False
            return row is not None and row[0] == "ok"


def _sources(data_dir: Path, runtime_dir: Path):
    bases = {"data": Path(data_dir), "runtime": Path(runtime_dir),
             "engine": Path(data_dir).parent}
    found = []
    for arcname, base_key, rel, kind in _ARTIFACTS:
        path = bases[base_key] / rel
        if path.is_file():
            found.append((arcname, path, kind))
    # Risk anchors live in the DATA directory (auto_trader.py writes
    # state_path = data_dir / demo-risk-<key>.json) — Round 76 globbed
    # the runtime directory and silently omitted them.
    for path in sorted(bases["data"].glob("demo-risk-*.json")):
        found.append((path.name, path, "file"))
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
    """Re-hash every entry and quick-check every SQLite store.

    Round 77: the bundle format is gated, duplicate and unlisted
    entries fail, and decompression bounds are enforced from the ZIP
    directory before any payload is read.
    """
    failures = []
    try:
        with zipfile.ZipFile(path) as zf:
            namelist = zf.namelist()
            names = set(namelist)
            if len(namelist) != len(names):
                failures.append("duplicate entries in bundle")
            if MANIFEST_NAME not in names:
                return {"ok": False, "failures": ["bundle manifest missing"]}
            manifest = json.loads(zf.read(MANIFEST_NAME))
            if manifest.get("format") != FORMAT:
                failures.append(
                    f"unsupported bundle format: {manifest.get('format')!r}")
            entries = manifest.get("entries", [])
            if len(entries) > MAX_ENTRIES:
                failures.append(f"too many entries: {len(entries)}")
            listed = [entry["name"] for entry in entries]
            if len(listed) != len(set(listed)):
                failures.append("duplicate entries in manifest")
            unlisted = names - {MANIFEST_NAME} - set(listed)
            if unlisted:
                failures.append(
                    "entries not listed in manifest: " + ", ".join(sorted(unlisted)))
            if sum(int(entry.get("bytes", 0)) for entry in entries) > MAX_TOTAL_BYTES:
                failures.append("bundle payload exceeds total size limit")
            checked = 0
            for entry in entries:
                name = entry["name"]
                if name not in names:
                    failures.append(f"{name}: missing from bundle")
                    continue
                info = zf.getinfo(name)
                if info.file_size > MAX_ENTRY_BYTES:
                    failures.append(f"{name}: entry exceeds size limit")
                    continue
                if (info.compress_size > 0
                        and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO):
                    failures.append(f"{name}: compression ratio exceeds limit")
                    continue
                data = zf.read(name)
                if len(data) != entry["bytes"] or _sha256(data) != entry["sha256"]:
                    failures.append(f"{name}: hash/size mismatch")
                    continue
                # Round 95: kind comes from the artifact table, not
                # the manifest (which travels with the payload and
                # can be relabelled); unknown names fail verify.
                kind = _kind_for(name)
                if kind is None:
                    failures.append(f"{name}: unknown bundle entry")
                    continue
                if kind == "sqlite" and not _quick_check_bytes(data):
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
            base = {"data": data_dir, "runtime": runtime_dir,
                    "engine": Path(data_dir).parent}[base_key]
            return base / rel
    # Round 77: anchor names must be a single path component — the
    # Round 76 prefix/suffix test let `trading/demo-risk-../../x.json`
    # escape the runtime directory.
    if "\\" in arcname or ".." in arcname:
        raise ValueError(f"Unsafe bundle entry: {arcname}")
    if arcname.startswith("demo-risk-") and arcname.endswith(".json") \
            and "/" not in arcname:
        return Path(data_dir) / arcname
    legacy = "trading/"
    if arcname.startswith(legacy + "demo-risk-") and arcname.endswith(".json"):
        rest = arcname[len(legacy):]
        if "/" not in rest:
            return Path(runtime_dir) / arcname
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
            # Round 77: O_EXCL closes the check-then-write race — a file
            # created after the conflict scan is never silently
            # truncated. A failure mid-import reports what was written;
            # there is still no rollback, so restore into empty state.
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(zf.read(name))
            except OSError as exc:
                raise OSError(
                    f"Import stopped at {name} ({exc}); already imported: "
                    f"{imported}. State may be mixed-generation — complete "
                    "the restore manually or clear the listed files and retry."
                ) from exc
            imported.append(name)
    return {"imported": imported}


def _default_dirs():
    engine_dir = Path(__file__).resolve().parent
    root = engine_dir.parents[1]
    return engine_dir / "data", root / ".runtime"


def main(argv=None) -> int:
    """CLI (Round 77): python -m state_bundle export|verify|import ..."""
    import argparse

    data_default, runtime_default = _default_dirs()
    parser = argparse.ArgumentParser(
        description="Verified BTCUSD state bundles. Treat the bundle file "
                    "as sensitive as the MT5 account itself.")
    parser.add_argument("--data-dir", default=str(data_default))
    parser.add_argument("--runtime-dir", default=str(runtime_default))
    sub = parser.add_subparsers(dest="command", required=True)
    p_export = sub.add_parser("export", help="write a bundle from current state")
    p_export.add_argument("dest")
    p_verify = sub.add_parser("verify", help="verify a bundle without importing")
    p_verify.add_argument("bundle")
    p_import = sub.add_parser("import", help="restore into EMPTY state locations")
    p_import.add_argument("bundle")
    args = parser.parse_args(argv)
    if args.command == "export":
        manifest = export_bundle(args.dest, data_dir=args.data_dir,
                                 runtime_dir=args.runtime_dir)
        print(f"Wrote {args.dest}: {len(manifest['entries'])} entries, "
              f"format {manifest['format']}, build {manifest['build']}")
        return 0
    if args.command == "verify":
        result = verify_bundle(args.bundle)
        print(json.dumps({k: result[k] for k in ("ok", "checked", "failures")}, indent=2))
        return 0 if result["ok"] else 1
    imported = import_bundle(args.bundle, data_dir=args.data_dir,
                             runtime_dir=args.runtime_dir)
    print(f"Imported {len(imported['imported'])} entries: {imported['imported']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
