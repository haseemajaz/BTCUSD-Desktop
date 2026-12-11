"""Append-only JSONL event log for reproducible signal lineage."""

from __future__ import annotations

from datetime import datetime, timezone
from datetime import datetime as DatetimeValue
import hashlib
import json
import os
import re
from pathlib import Path
from runtime_utils import resolve_project_path, process_file_lock, strict_json_loads, aware_utc
from _version import RULE_VERSION  # single source: _version.py
import copy
import threading
import weakref
from contextlib import contextmanager
from typing import Any


class AuditLogger:
    _locks_guard = threading.Lock()
    _path_locks: weakref.WeakValueDictionary[str, threading.RLock] = weakref.WeakValueDictionary()
    # Round 94: verified-snapshot cache keyed by resolved path.
    # Identity is (size, mtime_ns, inode, SHA-256 of the exact bytes):
    # any change to the file re-verifies fully, so fail-closed
    # semantics are preserved; only the parse/chain re-check is saved.
    _verified_cache: dict[str, tuple] = {}

    def __init__(self, path: str | Path = "data/audit_events.jsonl",
                 rule_version: str = RULE_VERSION):
        if not isinstance(rule_version, str) or not rule_version.strip():
            raise ValueError("Audit rule version must be non-empty text")
        self.path = resolve_project_path(path)
        self.rule_version = rule_version
        self.path.parent.mkdir(parents=True, exist_ok=True)
        key = str(self.path.resolve())
        with self._locks_guard:
            self._lock = self._path_locks.setdefault(key, threading.RLock())
        self._last_hash = None

    @staticmethod
    @contextmanager
    def _owned_handle(handle):
        """Close once; secondary close/diagnostic faults preserve active IO."""
        try:
            yield handle
        except BaseException as primary:
            try:
                handle.close()
            except BaseException as cleanup:
                try:
                    primary.add_note("Audit file close cleanup failed: " + type(cleanup).__name__)
                except BaseException:
                    pass
            raise
        else:
            handle.close()

    def _read_lines(self):
        try:
            handle = self.path.open("r", encoding="utf-8")
        except FileNotFoundError:
            return []  # Only absence at open is an empty history.
        with self._owned_handle(handle):
            return handle.read().splitlines()

    @staticmethod
    def _verify_lines(lines):
        """Parse and verify the exact snapshot; never alter source records."""
        checked, legacy, previous, chained_seen = 0, 0, None, False
        rows = []
        for line_number, line in enumerate(lines, 1):
            if not line.strip():
                continue
            try:
                record = strict_json_loads(line)
                rows.append(record)
                if "event_hash" not in record:
                    if chained_seen:
                        raise ValueError("unchained row after hash chain began")
                    legacy += 1
                    continue
                if (not isinstance(record.get("event_type"), str) or not record["event_type"].strip()
                        or not isinstance(record.get("rule_version"), str) or not record["rule_version"].strip()):
                    raise ValueError("Invalid chained audit envelope metadata")
                aware_utc(DatetimeValue.fromisoformat(record["event_time_utc"]), "Audit event timestamp")
                observed = record["event_hash"]
                if not isinstance(observed, str) or not re.fullmatch(r"[0-9a-f]{64}", observed):
                    raise ValueError("event hash is invalid")
                canonical = {key: value for key, value in record.items() if key != "event_hash"}
                expected = hashlib.sha256(json.dumps(canonical, sort_keys=True,
                    default=str, allow_nan=False).encode()).hexdigest()
                if observed != expected:
                    raise ValueError("event hash mismatch")
                if "previous_event_hash" not in record or record["previous_event_hash"] != previous:
                    raise ValueError("previous hash mismatch or missing chain link")
                previous, chained_seen = observed, True
                checked += 1
            except (ValueError, KeyError, TypeError) as exc:
                return {"ok": False, "checked": checked, "line": line_number,
                        "error": str(exc)}, rows
        return {"ok": True, "checked": checked, "legacy": legacy,
                "last_event_hash": previous}, rows

    def _check_known_head(self, result, rows):
        if result["ok"] and self._last_hash is not None and not any(
                row.get("event_hash") == self._last_hash for row in rows):
            return {"ok": False, "checked": result["checked"],
                    "error": "Audit history disappeared or rolled back from this writer's known head"}
        return result

    def _read_last_hash(self):
        result, rows = self._verify_lines(self._read_lines())
        if not result["ok"]:
            raise ValueError(f"Invalid audit history: {result}")
        self._verified_hashes = {row["event_hash"] for row in rows if "event_hash" in row}
        return result["last_event_hash"]

    def write(self, event_type: str, payload: dict[str, Any]) -> str:
        reserved = {"event_hash", "previous_event_hash", "event_time_utc", "event_type", "rule_version"}
        if not isinstance(payload, dict):
            raise ValueError("Audit payload must be an object")
        if reserved.intersection(payload):
            raise ValueError("Audit payload contains reserved lineage metadata")
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError("Audit event type must be a non-empty string")
        if not isinstance(self.rule_version, str) or not self.rule_version.strip():
            raise ValueError("Audit rule version must be non-empty text")
        try:
            # Own the exact JSON representation before canonical hashing.
            # This rejects oversized numbers/key collisions and canonicalizes
            # numeric dictionary keys so subsequent verification agrees.
            payload = strict_json_loads(json.dumps(payload, default=str, allow_nan=False))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"Audit payload cannot be represented as strict JSON: {exc}") from exc
        with self._lock, process_file_lock(self.path):
            # Fail closed on a corrupt history; do not reset the chain tail.
            tail = self._read_last_hash()
            if self._last_hash is not None and self._last_hash not in self._verified_hashes:
                raise ValueError("Audit history disappeared or rolled back from this writer's known head")
            self._last_hash = tail
            record = {
                **payload,
                "event_time_utc": datetime.now(timezone.utc).isoformat(),
                "event_type": event_type,
                "rule_version": self.rule_version,
                "previous_event_hash": self._last_hash,
            }
            canonical = json.dumps(record, sort_keys=True, default=str, allow_nan=False)
            record["event_hash"] = hashlib.sha256(canonical.encode()).hexdigest()
            separator = ""
            if self.path.exists() and self.path.stat().st_size:
                with self._owned_handle(self.path.open("rb")) as tail_handle:
                    tail_handle.seek(-1, os.SEEK_END)
                    if tail_handle.read(1) not in {b"\n", b"\r"}:
                        separator = "\n"
            line = separator + json.dumps(record, default=str, allow_nan=False) + "\n"
            with self._owned_handle(self.path.open("a", encoding="utf-8")) as handle:
                written = handle.write(line)
                if not isinstance(written, int) or isinstance(written, bool) or written != len(line):
                    raise OSError("Incomplete audit record write; history must be verified before retry")
                handle.flush()
                os.fsync(handle.fileno())
            self._last_hash = record["event_hash"]
            return self._last_hash

    def verify_chain(self) -> dict[str, Any]:
        """Verify one locked snapshot, including strict JSON and chain links."""
        try:
            with self._lock, process_file_lock(self.path):
                result, rows = self._verify_lines(self._read_lines())
                return self._check_known_head(result, rows)
        except (OSError, UnicodeDecodeError) as exc:
            return {"ok": False, "checked": 0, "error": str(exc)}

    def _file_identity(self, raw: bytes):
        try:
            stat = self.path.stat()
            meta = (stat.st_size, stat.st_mtime_ns, stat.st_ino)
        except OSError:
            meta = (len(raw), None, None)
        return (*meta, hashlib.sha256(raw).hexdigest())

    def load_verified(self):
        """Return only the records from the same snapshot that was verified.

        Round 94: an unchanged file (identical size/mtime/inode and
        byte hash) serves the previously verified snapshot instead of
        re-parsing and re-hashing every chain link per request. Any
        change re-verifies fully; a corrupt file still raises and is
        never cached."""
        with self._lock, process_file_lock(self.path):
            # Owned-handle read: only absence at open is an empty
            # history; post-open read/close faults propagate (the
            # Round 64 ownership contract), never empty history.
            try:
                handle = self.path.open("r", encoding="utf-8")
            except FileNotFoundError:
                raw = b""
            else:
                with self._owned_handle(handle):
                    raw = handle.read().encode("utf-8")
            identity = self._file_identity(raw)
            key = str(self.path.resolve())
            cached = self._verified_cache.get(key)
            if cached is not None and cached[0] == identity:
                rows = copy.deepcopy(cached[1])
                result = self._check_known_head(
                    {"ok": True, "checked": len(rows)}, rows)
                if not result["ok"]:
                    raise ValueError(f"Invalid audit history: {result}")
                return rows
            result, rows = self._verify_lines(
                raw.decode("utf-8").splitlines())
            result = self._check_known_head(result, rows)
            if not result["ok"]:
                self._verified_cache.pop(key, None)
                raise ValueError(f"Invalid audit history: {result}")
            self._verified_cache[key] = (identity, copy.deepcopy(rows))
            return rows

    def signal(self, pattern, *, data_timestamp, filter_context: dict,
               trade_plan: dict) -> str:
        return self.write("signal_decision", {
            "data_timestamp": str(data_timestamp),
            "pattern": pattern.name,
            "pattern_type": pattern.ptype.value,
            "timeframe": pattern.timeframe,
            "side": pattern.signal,
            "ranking_score": pattern.confidence,
            "score_semantics": getattr(
                pattern, "_score_semantics", "ranking_score_not_probability"
            ),
            "score_components": getattr(pattern, "_score_components", {}),
            "grade": getattr(pattern, "_grade", "?"),
            "entry": pattern.entry,
            "stop_loss": pattern.stop_loss,
            "take_profit": pattern.take_profit,
            "filter_context": filter_context,
            "trade_plan": trade_plan,
        })