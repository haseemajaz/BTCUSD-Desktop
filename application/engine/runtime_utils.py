"""Small dependency-free runtime safety helpers for BTCUSD Super Agent."""

import json
import csv
import ipaddress
import math
import os
import secrets
import tempfile
from decimal import Decimal, ROUND_FLOOR, InvalidOperation
from datetime import datetime, timezone
from contextlib import contextmanager
from numbers import Real
from pathlib import Path
from urllib.parse import urlsplit

PROJECT_DIR = Path(__file__).resolve().parent


def is_loopback_bind(host):
    """Return True only for explicit local-only bind targets."""
    normalized = (host or "").strip().lower()
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def valid_api_token(configured, supplied):
    """Validate an optional API token without timing-sensitive equality."""
    if not all(isinstance(value, str) and value and value.isascii()
               for value in (configured, supplied)):
        return False
    return secrets.compare_digest(supplied, configured)


def safe_mutation_origin(origin, host_url, configured_origin=""):
    """Reject browser DNS-rebinding origins while allowing local UI requests."""
    origin = (origin or "").rstrip("/")
    if not origin:
        return True
    configured_origin = (configured_origin or "").rstrip("/")
    if configured_origin and origin == configured_origin:
        return True
    try:
        source = urlsplit(origin)
        target = urlsplit(host_url)
        if (
            source.scheme not in {"http", "https"}
            or target.scheme not in {"http", "https"}
            or source.username is not None or source.password is not None
            or target.username is not None or target.password is not None
            or not source.hostname or not target.hostname
            or not is_loopback_bind(source.hostname)
            or not is_loopback_bind(target.hostname)
        ):
            return False
        source_port = source.port or (443 if source.scheme == "https" else 80)
        target_port = target.port or (443 if target.scheme == "https" else 80)
        return source.scheme == target.scheme and source_port == target_port
    except (TypeError, ValueError):
        return False


def resolve_project_path(path):
    """Resolve packaged relative paths without depending on process cwd."""
    candidate = Path(path).expanduser()
    return candidate if candidate.is_absolute() else PROJECT_DIR / candidate


def ensure_distinct_output(output_path, *source_paths):
    """Reject stable output aliases without creating directories or files.

    Relative paths follow the project root. Symlinks and existing hard links
    are checked conservatively; hostile retargeting after this check is not
    protected. Call before source reads and again immediately before writing.
    """
    output = resolve_project_path(output_path)
    for source_path in source_paths:
        source = resolve_project_path(source_path)
        if output.resolve() == source.resolve():
            raise ValueError("Output destination aliases a protected input or lock file")
        try:
            same = output.samefile(source)
        except FileNotFoundError:
            same = False
        if same:
            raise ValueError("Output destination aliases a protected input or lock file")
    return output


def _lock_cleanup_note(primary, action, cleanup):
    """Best-effort diagnostics cannot replace a primary lock/body error."""
    try:
        primary.add_note(f"Process lock {action} cleanup failed: {type(cleanup).__name__}")
    except BaseException:
        pass


def _close_lock_handle(handle, primary=None):
    try:
        handle.close()
    except BaseException as cleanup:
        if primary is None:
            raise
        _lock_cleanup_note(primary, "close", cleanup)


@contextmanager
def process_file_lock(path):
    """Serialize cooperating processes on a stable companion lock file.

    Never replace/delete this .lock file while writers are active. Acquisition
    must complete before entry. Cleanup preserves the first failure; otherwise
    unlock/close failures propagate. No failed-native-close guarantee is made.
    """
    lock_path = resolve_project_path(str(path) + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+b")
    acquired = False
    try:
        if os.name == "nt":
            import msvcrt
            if os.fstat(handle.fileno()).st_size == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            def unlock():
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            def unlock():
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        acquired = True
        yield
    except BaseException as primary:
        if acquired:
            try:
                unlock()
            except BaseException as cleanup:
                _lock_cleanup_note(primary, "unlock", cleanup)
        _close_lock_handle(handle, primary)
        raise
    else:
        try:
            unlock()
        except BaseException as primary:
            _close_lock_handle(handle, primary)
            raise
        _close_lock_handle(handle)


def strict_csv_rows(handle, label="CSV"):
    """Strict Excel-dialect framing with a typed validation failure."""
    try:
        yield from csv.reader(handle, strict=True)
    except csv.Error as exc:
        raise ValueError(f"{label} syntax is invalid: {exc}") from exc


def strict_json_loads(text, *, require_object=True):
    """Reject non-standard constants and numbers that overflow JSON doubles."""
    def parse_float(raw):
        value = float(raw)
        if not math.isfinite(value):
            raise ValueError("JSON number is non-finite")
        if value == 0:
            try:
                nonzero = Decimal(raw) != 0
            except InvalidOperation as exc:
                raise ValueError("JSON number exponent exceeds supported precision") from exc
            if nonzero:
                raise ValueError("JSON nonzero number underflows supported float precision")
        return value
    def parse_int(raw):
        value = int(raw)
        try:
            if not math.isfinite(value):
                raise ValueError("JSON integer is outside finite numeric range")
        except OverflowError as exc:
            raise ValueError("JSON integer is outside finite numeric range") from exc
        return value
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON object key: {key}")
            result[key] = value
        return result
    try:
        result = json.loads(text, object_pairs_hook=unique_object,
            parse_float=parse_float, parse_int=parse_int,
            parse_constant=lambda value: (_ for _ in ()).throw(ValueError(f"non-standard JSON constant: {value}")))
    except RecursionError as exc:
        raise ValueError("JSON nesting exceeds supported depth") from exc
    if require_object and not isinstance(result, dict):
        raise ValueError("JSON packet must be an object")
    return result


class JsonSnapshotIOError(OSError):
    """Post-open missing-file fault; never a missing-source fallback."""


def strict_json_read(path, *, max_bytes=20_000_000, require_object=True):
    """Read a bounded snapshot; only open-time absence remains FileNotFoundError.

    Own the opened handle and preserve the first IO error/interruption through
    secondary close or diagnostic failures. Cleanup is best effort, not a
    guarantee that a genuinely failing native close releases its resource.
    """
    if not isinstance(max_bytes, int) or isinstance(max_bytes, bool) or max_bytes < 1:
        raise ValueError("JSON size limit must be a positive integer")
    handle = resolve_project_path(path).open("rb")
    try:
        content = handle.read(max_bytes + 1)
    except BaseException as primary:
        try:
            handle.close()
        except BaseException as cleanup:
            try:
                primary.add_note(f"JSON read close cleanup failed: {type(cleanup).__name__}")
            except BaseException:
                pass
        if isinstance(primary, FileNotFoundError):
            raise JsonSnapshotIOError("JSON snapshot IO failed after opening the source") from primary
        raise
    else:
        try:
            handle.close()
        except FileNotFoundError as primary:
            raise JsonSnapshotIOError("JSON snapshot IO failed after opening the source") from primary
    if len(content) > max_bytes:
        raise ValueError("JSON packet exceeds safety size limit")
    return strict_json_loads(content.decode("utf-8"), require_object=require_object)


def _publication_note(primary, action, cleanup):
    """Secondary cleanup diagnostics cannot replace the publication failure."""
    try:
        primary.add_note(f"Atomic write {action} cleanup failed: {type(cleanup).__name__}")
    except BaseException:
        pass


def _atomic_utf8_write(path, text, *, newline=None):
    """Own raw descriptor, then handle; replace only after flush/fsync/close.

    Python exceptions/interruption receive best-effort cleanup. Process kill,
    power loss and interrupted native replacement do not imply rollback.
    """
    destination = resolve_project_path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=destination.name + ".", suffix=".tmp", dir=destination.parent
    )
    handle = None
    try:
        handle = os.fdopen(fd, "w", encoding="utf-8", newline=newline)
        fd = None  # Ownership transferred to the file object.
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
        handle.close()
        handle = None
        os.replace(temporary, destination)
    except BaseException as primary:
        try:
            if handle is not None:
                handle.close()
            elif fd is not None:
                os.close(fd)
        except BaseException as cleanup:
            _publication_note(primary, "close", cleanup)
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass  # Replace may already have committed before interruption.
        except BaseException as cleanup:
            _publication_note(primary, "unlink", cleanup)
        raise


def atomic_json_write(path, payload):
    """Write prevalidated strict JSON with exception-safe resource ownership.

    Round 77: returns True when the file was written, False when the
    on-disk content already equals the new serialization — the scan
    loops republish several packets every cycle, and in quiet cycles
    most are byte-identical, so the write+fsync+replace is skipped.
    The comparison reads the actual file, so external changes and
    other writers are never masked by a stale in-process cache.
    """
    # Validate the exact serialization before filesystem changes.
    try:
        encoded = json.dumps(payload, indent=2, default=str, allow_nan=False)
    except RecursionError as exc:
        raise ValueError("JSON nesting exceeds supported depth") from exc
    strict_json_loads(encoded, require_object=False)
    try:
        if resolve_project_path(path).read_text(encoding="utf-8") == encoded:
            return False
    except OSError:
        pass
    _atomic_utf8_write(path, encoded)
    return True


def atomic_text_write(path, text):
    """Write UTF-8/LF text without exposing a partial destination file."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    _atomic_utf8_write(path, text, newline="\n")


def finite_number(value):
    """A finite real numeric control, never a boolean or numeric string."""
    try:
        return isinstance(value, Real) and not isinstance(value, bool) and math.isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


def finite_float(value, label="Numeric value"):
    """Finite Real-to-float conversion that never erases nonzero into zero.

    True/signed zero and supported subnormals remain valid. This is not an
    arbitrary-precision converter or a check of later arithmetic/rounding.
    """
    if not finite_number(value):
        raise ValueError(f"{label} must be a finite real number")
    try:
        result = float(value)
        if result == 0 and value != 0:
            raise ValueError(f"{label} underflows supported float precision")
        return result
    except (TypeError, OverflowError) as exc:
        raise ValueError(f"{label} cannot be represented as a finite float") from exc


def finite_sum(values, label="Aggregate"):
    """Accumulate validated numbers without hiding overflow in a report."""
    try:
        total = math.fsum(values)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{label} is non-finite or invalid") from exc
    if not math.isfinite(total):
        raise ValueError(f"{label} is non-finite")
    return total


def aware_utc(value, label="Timestamp"):
    """Validate a real aware datetime and normalize it before comparisons."""
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError(f"{label} must be timezone-aware")
    try:
        if value.utcoffset() is None:
            raise ValueError("Missing UTC offset")
        return value.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError) as exc:
        raise ValueError(f"{label} must be timezone-aware and representable in UTC") from exc


def floor_volume(value, step):
    """Floor decimal broker volumes without an upward floating-point epsilon."""
    return float((Decimal(str(value)) / Decimal(str(step))).to_integral_value(
        rounding=ROUND_FLOOR) * Decimal(str(step)))


def calculate_position_size(balance, risk_pct, entry, stop_loss, tick_size,
                            tick_value, volume_min, volume_max, volume_step):
    """Validate broker inputs and return a conservative advisory lot size."""
    values = (balance, risk_pct, entry, stop_loss, tick_size, tick_value,
              volume_min, volume_max, volume_step)
    try:
        if any(isinstance(value, bool) for value in values):
            raise ValueError("Boolean sizing values are invalid")
        values = tuple(float(value) for value in values)
    except (TypeError, ValueError, OverflowError):
        return {"error": "All position-size inputs must be finite numbers"}, 400
    if not all(math.isfinite(value) for value in values):
        return {"error": "All position-size inputs must be finite numbers"}, 400
    (balance, risk_pct, entry, stop_loss, tick_size, tick_value,
     volume_min, volume_max, volume_step) = values
    if min(balance, entry, stop_loss, tick_size, tick_value,
           volume_min, volume_max, volume_step) <= 0:
        return {"error": "Balance, prices, tick values, and volumes must be positive"}, 400
    if not 0 < risk_pct <= 10:
        return {"error": "risk_pct must be greater than 0 and no more than 10"}, 400
    if volume_max < volume_min or volume_step > volume_max or volume_step < 1e-8:
        return {"error": "Broker volume limits are inconsistent or unsupported"}, 400
    distance = abs(entry - stop_loss)
    if distance == 0:
        return {"error": "Entry and stop loss must be different"}, 400
    risk_usd = balance * risk_pct / 100
    risk_per_lot = distance / tick_size * tick_value
    if not all(math.isfinite(x) and x > 0 for x in (risk_usd, risk_per_lot)):
        return {"error": "Derived position risk is non-finite or non-positive"}, 400
    raw = risk_usd / risk_per_lot
    if not math.isfinite(raw):
        return {"error": "Derived volume is non-finite"}, 400
    lot_size = floor_volume(min(raw, volume_max), volume_step)
    # The published lot size must be supported by the fixed eight-place API.
    published = round(lot_size, 8)
    if not math.isclose(published, lot_size, rel_tol=0, abs_tol=1e-12):
        return {"error": "Broker volume precision exceeds eight decimal places"}, 400
    actual = risk_per_lot * published
    if published < volume_min:
        return {"error": "Broker minimum volume exceeds risk budget",
                "risk_usd": round(risk_usd, 2)}, 422
    if not math.isfinite(actual) or actual > risk_usd:
        return {"error": "Published volume would exceed risk budget"}, 422
    return {
        "lot_size": published, "stop_distance": round(distance, 8),
        "risk_usd": round(risk_usd, 2), "risk_actual": round(actual, 2),
        "risk_pct": risk_pct, "balance": balance,
    }, 200
