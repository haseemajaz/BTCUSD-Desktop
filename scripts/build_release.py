"""Build a BTCUSD Desktop release ZIP (Round 74, Foundations).

One command replaces the old hand-synced process:

    py scripts/build_release.py [--out DIR]

It will:
  1. Read the version from application/engine/_version.py (the single
     source of truth) and fail if pyproject.toml disagrees.
  2. Regenerate application/engine/MANIFEST_SHA256.txt for the current
     engine tree and verify it with the project's own integrity_check.
  3. Zip the shippable package (no .git, no __pycache__, no .runtime,
     no tests' __pycache__) as BTCUSD_Desktop_<label>_<version>.zip
     (--label defaults to Round75; it was hardcoded to Round74 before).
  4. Print the test-count reminder: run the suite before shipping.

It does NOT run the tests, sign the ZIP, or place any broker orders.
Hashes detect accidental changes; they are not a security certification.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "application" / "engine"
EXCLUDE_DIRS = {".git", "__pycache__", ".runtime", "node_modules"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo"}


def load_version() -> str:
    spec = importlib.util.spec_from_file_location("_version", ENGINE / "_version.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.__version__


def check_pyproject_agrees(version: str) -> None:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    expected = f'version = "{version.removesuffix("-btc")}"'
    if expected not in text:
        raise SystemExit(f"pyproject.toml does not carry {expected} — fix the drift, then rebuild.")


def regenerate_engine_manifest() -> int:
    lines = []
    for path in sorted(ENGINE.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(ENGINE)
        if any(part in EXCLUDE_DIRS for part in rel.parts):
            continue
        if path.suffix in EXCLUDE_SUFFIXES or path.name == "MANIFEST_SHA256.txt":
            continue
        if rel.parts[0] == "logs":
            continue  # generated logs are not shipped source
        if rel.parts[0] == "data" and not path.name.endswith(".example.csv"):
            continue  # only the example CSVs ship; generated data does not
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {rel.as_posix()}")
    manifest = ENGINE / "MANIFEST_SHA256.txt"
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(lines)


def verify_engine_manifest() -> None:
    sys.path.insert(0, str(ENGINE))
    import integrity_check

    result = integrity_check.verify_manifest(ENGINE)
    if not result.get("ok"):
        raise SystemExit(f"Engine manifest verification failed: {result}")


def check_html_versions(version: str) -> None:
    """Fail if shipped HTML references a version NEWER than this release.

    Older references are legitimate history; a newer one is the drift the
    Round 75 audit found (market_terminal.html cited v3.9.103, which never
    shipped). Round 75 addition.
    """
    import re

    current = tuple(int(p) for p in version.removesuffix("-btc").split("."))
    html_files = list(ENGINE.glob("*.html")) + [ROOT / "application" / "trade_setup.html"]
    offenders = []
    for path in html_files:
        for match in re.finditer(r"v(\d+)\.(\d+)\.(\d+)", path.read_text(encoding="utf-8")):
            if tuple(int(g) for g in match.groups()) > current:
                offenders.append(f"{path.name}: v{match.group(1)}.{match.group(2)}.{match.group(3)}")
    if offenders:
        raise SystemExit(f"HTML references versions newer than {version}: {offenders}")


def build_zip(version: str, out_dir: Path, label: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"BTCUSD_Desktop_{label}_{version}.zip"
    count = 0
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(ROOT.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(ROOT)
            if any(part in EXCLUDE_DIRS for part in rel.parts):
                continue
            if path.suffix in EXCLUDE_SUFFIXES:
                continue
            if rel.parts[0] == "dist":
                continue
            zf.write(path, rel.as_posix())
            count += 1
    print(f"Wrote {target} ({count} files, {target.stat().st_size / 1e6:.1f} MB)")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(ROOT / "dist"), help="output directory for the ZIP")
    parser.add_argument("--label", default="Round75",
                        help="release label in the ZIP name (was hardcoded to Round74)")
    args = parser.parse_args()

    version = load_version()
    check_pyproject_agrees(version)
    check_html_versions(version)
    entries = regenerate_engine_manifest()
    verify_engine_manifest()
    print(f"Version {version}: engine manifest regenerated ({entries} entries) and verified.")
    build_zip(version, Path(args.out), args.label)
    print("Reminder: run the full unittest suite and the browser checks before shipping.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
