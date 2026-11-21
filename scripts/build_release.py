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
     (--label defaults to Round76; it was hardcoded to Round74 before).
     Round 76 adds: the notices-vs-pins check, the README-round check, and
     the engine/_build.py stamp written before the manifest step.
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


def write_build_stamp(label: str) -> None:
    """Stamp the release label into engine/_build.py (Round 76).

    The round used to exist only in the ZIP filename; the stamp makes it
    visible at runtime (system status payload, window title) so two installs
    on the same engine version can be told apart. Written before the
    manifest is regenerated so the stamp is hash-covered like any source.
    """
    (ENGINE / "_build.py").write_text(
        '"""Build stamp — written by scripts/build_release.py."""\n\n'
        f'BUILD_LABEL = "{label}"\n',
        encoding="utf-8")


def _pins() -> dict:
    pins = {}
    for req in (ENGINE / "requirements.txt",
                ROOT / "application" / "requirements-desktop.txt"):
        for line in req.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "==" in line:
                name, version = line.split("==", 1)
                pins[name.strip().lower()] = version.split(";")[0].strip()
    return pins


def check_notices_agree() -> None:
    """Fail if THIRD-PARTY-NOTICES.md versions drift from the pins (Round 76).

    The notices file's own rule — update it in the same commit as a pin
    change — was missed when Round 75 bumped Flask/flask-cors. This check
    makes the rule mechanical: every pinned component's table row must
    carry the pinned version.
    """
    import re

    rows = {}
    for line in (ROOT / "THIRD-PARTY-NOTICES.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[0] and cells[0].lower() != "component":
            match = re.search(r"\d+(?:\.\d+)+", cells[1])
            if match:
                rows[cells[0].lower()] = match.group(0)
    drift = []
    for name, version in _pins().items():
        # A row matches a pin on exact name, or name + space/paren qualifier
        # ("MetaTrader5 (Python package)"). A hyphen does NOT qualify:
        # "flask" must never match the "flask-cors" row or vice versa.
        found = next((v for row_name, v in rows.items()
                      if row_name == name or row_name.startswith(name + " ")
                      or row_name.startswith(name + "(")), None)
        if found != version:
            drift.append(f"{name}: notices say {found}, pins say {version}")
    if drift:
        raise SystemExit(f"THIRD-PARTY-NOTICES.md drifted from the pins: {drift}")


def check_readme_round(label: str) -> None:
    """Fail if the README's stated package round != the release label."""
    import re

    match = re.search(r"package Round (\d+)", (ROOT / "README.md").read_text(encoding="utf-8"))
    label_match = re.search(r"(\d+)", label)
    if match and label_match and match.group(1) != label_match.group(1):
        raise SystemExit(
            f"README says package Round {match.group(1)} but the label is {label} "
            "— fix the drift, then rebuild.")


APP_MANIFEST_PATHS = (
    "application/bootstrap.py",
    "application/desktop_app.py",
    "application/desktop_host.py",
    "application/auto_trader.py",
    "application/trade_setup.html",
    "application/requirements-desktop.txt",
    "RUN_BTCUSD.bat",
)


def regenerate_app_manifest() -> int:
    """Hash the application layer into a repo-root manifest (Round 76).

    The engine manifest never covered the launcher, the desktop shell or
    the execution module — the trust path itself was unhashed. Paths are
    repo-root-relative; integrity_check verifies this manifest too.
    """
    lines = []
    for rel in APP_MANIFEST_PATHS:
        path = ROOT / rel
        if not path.is_file():
            raise SystemExit(f"Application manifest source missing: {rel}")
        lines.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {rel}")
    (ROOT / "MANIFEST_SHA256.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(lines)


def verify_app_manifest() -> None:
    sys.path.insert(0, str(ENGINE))
    import integrity_check

    result = integrity_check.verify_manifest(ROOT)
    if not result.get("ok"):
        raise SystemExit(f"Application manifest verification failed: {result}")


# Generated state must never ship (Round 76): the manifest deliberately
# excludes it, so the ZIP must too — a build from a worked-in tree
# previously packaged the builder's own databases, packets and logs.
GENERATED_SUFFIXES = {".db", ".sqlite3", ".jsonl"}
GENERATED_NAMES = {"last-good-workspace.json", "public_market_cache.json"}


def _is_generated_state(rel: Path) -> bool:
    parts = rel.parts
    if parts[:2] == ("application", "engine") and len(parts) > 2:
        if parts[2] == "logs":
            return True
        if parts[2] == "data" and not rel.name.endswith(".example.csv"):
            return True
    if rel.suffix in GENERATED_SUFFIXES:
        return True
    if rel.name in GENERATED_NAMES or rel.name.startswith("demo-risk-"):
        return True
    if rel.name.startswith("latest_") and rel.suffix == ".json":
        return True
    return False


def audit_zip(target: Path) -> None:
    """Fail the build if the finished ZIP contains generated state."""
    with zipfile.ZipFile(target) as zf:
        offenders = [name for name in zf.namelist()
                     if _is_generated_state(Path(name))]
    if offenders:
        raise SystemExit(f"ZIP contains generated state: {offenders}")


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
            if _is_generated_state(rel):
                continue
            zf.write(path, rel.as_posix())
            count += 1
    audit_zip(target)
    print(f"Wrote {target} ({count} files, {target.stat().st_size / 1e6:.1f} MB)")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(ROOT / "dist"), help="output directory for the ZIP")
    parser.add_argument("--label", default="Round76",
                        help="release label in the ZIP name (was hardcoded to Round74)")
    args = parser.parse_args()

    version = load_version()
    check_pyproject_agrees(version)
    check_html_versions(version)
    check_notices_agree()
    check_readme_round(args.label)
    write_build_stamp(args.label)
    entries = regenerate_engine_manifest()
    verify_engine_manifest()
    app_entries = regenerate_app_manifest()
    verify_app_manifest()
    print(f"Version {version}: engine manifest regenerated ({entries} entries) and verified; "
          f"application manifest ({app_entries} entries) verified.")
    build_zip(version, Path(args.out), args.label)
    print("Reminder: run the full unittest suite and the browser checks before shipping.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
