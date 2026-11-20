"""Summarize forward-demo audit events and optional completed outcomes."""

from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import math
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from runtime_utils import atomic_json_write, aware_utc, resolve_project_path, ensure_distinct_output
from audit_log import AuditLogger


def load_jsonl(path):
    """Load only a hash-verified, strict-JSON audit snapshot."""
    return AuditLogger(path).load_verified()


def _csv_number(value, label, *, positive=False):
    """CSV numerics are text; do not silently turn nonzero decimals into 0R."""
    try:
        number = float(value)
        decimal = Decimal(value.strip())
    except (AttributeError, TypeError, ValueError, InvalidOperation) as exc:
        raise ValueError(label + " must be numeric") from exc
    if not math.isfinite(number) or not decimal.is_finite():
        raise ValueError(label + " must be finite")
    if number == 0 and decimal != 0:
        raise ValueError(label + " underflows supported float precision")
    if positive and number <= 0:
        raise ValueError(label + " must be positive")
    return number


def _csv_time(value, label, earliest, report_time):
    try:
        when = aware_utc(datetime.fromisoformat(value), label)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(label + " must be a timezone-aware timestamp") from exc
    if when < earliest or when > report_time:
        raise ValueError(label + " is outside decision/admission/report chronology")
    return when


def _strict_csv_rows(reader):
    try:
        yield from reader
    except csv.Error as exc:
        raise ValueError("Outcome CSV syntax is invalid: " + str(exc)) from exc


def build_report(audit_path, outcomes_path):
    audit_path = resolve_project_path(audit_path)
    outcomes_path = resolve_project_path(outcomes_path)
    audit_file_present = audit_path.exists()
    audit_rows = load_jsonl(audit_path)
    events = [
        row for row in audit_rows
        if row.get("event_type") == "signal_decision"
    ]
    event_hashes = [row.get("event_hash") for row in events]
    if any(not isinstance(value, str) or not value for value in event_hashes):
        raise ValueError("Signal-decision audit rows require event hashes")
    if len(event_hashes) != len(set(event_hashes)):
        raise ValueError("Duplicate signal-decision event hashes")
    event_by_hash = {event["event_hash"]: event for event in events}
    versions = {event.get("rule_version") for event in events}
    if any(not isinstance(version, str) or not version.strip() for version in versions):
        raise ValueError("Signal decisions require a rule version")
    if len(versions) > 1:
        raise ValueError("Mixed decision rule versions cannot share a fixed-ruleset demo report")
    rule_version = next(iter(versions), None)
    eligible = {}
    event_times = {}
    report_time = datetime.now(timezone.utc)
    for event in events:
        try:
            observed = aware_utc(datetime.fromisoformat(event.get("event_time_utc")), "Decision event time")
        except (TypeError, ValueError) as exc:
            raise ValueError("Decision event time is invalid") from exc
        if observed > report_time:
            raise ValueError("Decision event time is in the future")
        event_times[event["event_hash"]] = observed
        if event.get("side") not in {"BUY", "SELL"}:
            raise ValueError("Signal side is invalid")
        plan = event.get("trade_plan")
        if not isinstance(plan, dict) or not isinstance(plan.get("approved"), bool):
            raise ValueError("Signal approved flag must be boolean")
        if "side" in plan and plan["side"] != event["side"]:
            raise ValueError("Trade-plan side disagrees with audited signal")
        context = event.get("filter_context", {})
        if not isinstance(context, dict):
            raise ValueError("Signal context must be an object")
        regime = context.get("regime", {})
        if not isinstance(regime, dict):
            raise ValueError("Signal regime must be an object")
        if not isinstance(event.get("grade"), str):
            raise ValueError("Signal grade must be text")
        portfolio = context.get("portfolio_risk")
        portfolio_allowed = True
        if portfolio is not None:
            if not isinstance(portfolio, dict) or not isinstance(portfolio.get("allowed"), bool):
                raise ValueError("Portfolio allowed flag must be boolean")
            portfolio_allowed = portfolio["allowed"]
        key = event["event_hash"]
        eligible[key] = plan["approved"] and portfolio_allowed
    admissions = {}
    admission_evidence = {}
    allowed_ids, allowed_signals = set(), set()
    positions = {row.get("event_hash"): i for i, row in enumerate(audit_rows) if row.get("event_type") == "signal_decision"}
    for i, row in enumerate(audit_rows):
        if row.get("event_type") != "paper_admission" or "decision_event_hash" not in row:
            continue  # Explicit joins did not exist in older releases.
        key = row["decision_event_hash"]
        if not isinstance(key, str) or key not in event_by_hash or key in admissions:
            raise ValueError("Invalid or duplicate paper-admission decision linkage")
        if row.get("rule_version") != event_by_hash[key].get("rule_version"):
            raise ValueError("Admission rule version disagrees with its decision")
        try:
            admitted_at = aware_utc(datetime.fromisoformat(row.get("event_time_utc")), "Admission event time")
        except (TypeError, ValueError) as exc:
            raise ValueError("Admission event time is invalid") from exc
        if positions[key] >= i or admitted_at < event_times[key] or admitted_at > report_time:
            raise ValueError("Paper-admission chronology is invalid")
        decision = row.get("portfolio_risk")
        if not isinstance(decision, dict) or not isinstance(decision.get("allowed"), bool):
            raise ValueError("Admission allowed flag must be boolean")
        trade_id = row.get("trade_id")
        if decision["allowed"]:
            signal_id = row.get("signal_id")
            if not isinstance(trade_id, int) or isinstance(trade_id, bool) or not 1 <= trade_id <= 2**63-1:
                raise ValueError("Allowed admission requires a valid paper trade ID")
            if not isinstance(signal_id, str) or not signal_id.strip():
                raise ValueError("Allowed admission requires a signal ID")
            if trade_id in allowed_ids or signal_id in allowed_signals:
                raise ValueError("Duplicate admitted paper-trade or signal identity")
            if not eligible[key]:
                raise ValueError("Allowed admission contradicts a blocked decision")
            allowed_ids.add(trade_id);allowed_signals.add(signal_id)
        elif trade_id is not None:
            raise ValueError("Blocked admission cannot contain a paper trade ID")
        admissions[key] = decision["allowed"]
        admission_evidence[key] = {"trade_id":trade_id,"signal_id":row.get("signal_id"),"time":admitted_at}
    for key, allowed in admissions.items():
        eligible[key] = eligible[key] and allowed
    outcomes = {}
    evidence_counts = {"with_trade_id":0,"with_signal_id":0,"with_fill_prices":0,
                       "with_slippage":0,"with_opened_time":0,"with_closed_time":0}
    outcome_file_present = Path(outcomes_path).exists()
    if outcome_file_present:
        with Path(outcomes_path).open(newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle, strict=True)
            try:
                header = reader.fieldnames
            except csv.Error as exc:
                raise ValueError("Outcome CSV header syntax is invalid: " + str(exc)) from exc
            if not header or any(not name.strip() for name in header):
                raise ValueError("Outcome CSV headers must be non-empty")
            names = [name.strip().lower() for name in header]
            if len(set(names)) != len(names) or not {"event_hash", "pnl_r"}.issubset(names):
                raise ValueError("Outcome CSV has duplicate headers or lacks required fields")
            reader.fieldnames = names
            for row in _strict_csv_rows(reader):
                if None in row or any(value is None for value in row.values()):
                    raise ValueError("Outcome CSV row width does not match its headers")
                event_hash = row.get("event_hash", "")
                if not event_hash or event_hash in outcomes:
                    raise ValueError("Outcome hashes must be unique and non-empty")
                pnl_r = _csv_number(row["pnl_r"], "Outcome R")
                row["pnl_r"] = pnl_r
                if event_hash not in event_by_hash:
                    raise ValueError("Outcome references an unknown signal hash")
                if not eligible[event_hash]:
                    raise ValueError("Outcome references a blocked signal/admission")
                event = event_by_hash[event_hash]
                if row.get("side") and row["side"].strip().upper() != event["side"]:
                    raise ValueError("Outcome side disagrees with audited signal")
                status = row.get("status", "").strip().upper()
                outcome = row.get("outcome", "").strip().upper()
                if status and outcome and status != outcome:
                    raise ValueError("Outcome and status columns disagree")
                status = status or outcome
                if status and (status not in {"WIN", "LOSS", "EXPIRED", "TIME"}
                    or (status == "WIN" and pnl_r <= 0) or (status == "LOSS" and pnl_r >= 0)):
                    raise ValueError("Outcome status and R disagree")
                admission = admission_evidence.get(event_hash)
                for field in ("trade_id", "signal_id"):
                    supplied = row.get(field, "")
                    if not supplied.strip():
                        continue
                    if admission is None or not admissions[event_hash]:
                        raise ValueError("Outcome identity requires an explicit allowed admission")
                    if field == "trade_id":
                        if (not re.fullmatch(r"[1-9][0-9]{0,18}", supplied)
                                or int(supplied) > 2**63-1 or int(supplied) != admission[field]):
                            raise ValueError("Outcome trade ID disagrees with admission")
                    elif supplied != admission[field]:
                        raise ValueError("Outcome signal ID disagrees with admission")
                    evidence_counts["with_" + field] += 1
                entry_text, exit_text = row.get("actual_entry", ""), row.get("actual_exit", "")
                if bool(entry_text.strip()) != bool(exit_text.strip()):
                    raise ValueError("Outcome actual fill prices require both entry and exit")
                if entry_text.strip():
                    row["actual_entry"] = _csv_number(entry_text, "Actual entry", positive=True)
                    row["actual_exit"] = _csv_number(exit_text, "Actual exit", positive=True)
                    evidence_counts["with_fill_prices"] += 1
                if row.get("fill_slippage", "").strip():
                    row["fill_slippage"] = _csv_number(row["fill_slippage"], "Fill slippage")
                    evidence_counts["with_slippage"] += 1
                earliest = admission["time"] if admission is not None else event_times[event_hash]
                opened = None
                if row.get("opened_utc", "").strip():
                    opened = _csv_time(row["opened_utc"], "Outcome opening time", earliest, report_time)
                    evidence_counts["with_opened_time"] += 1
                if row.get("closed_utc", "").strip():
                    _csv_time(row["closed_utc"], "Outcome closing time", opened or earliest, report_time)
                    evidence_counts["with_closed_time"] += 1
                outcomes[event_hash] = row

    completed = [
        (event, outcomes[event["event_hash"]])
        for event in events if event["event_hash"] in outcomes
    ]
    pnl = [row["pnl_r"] for _, row in completed]
    by_regime, by_side = defaultdict(list), defaultdict(list)
    for event, outcome in completed:
        value = outcome["pnl_r"]
        side = str(event.get("side", "")).upper()
        if side not in {"BUY", "SELL"}:
            raise ValueError("Completed signal side is invalid")
        by_side[side].append(value)
        regime = event.get("filter_context", {}).get(
            "regime", {}
        ).get("name", "UNKNOWN")
        by_regime[str(regime)].append(value)

    def checked_sum(values):
        try:
            value = math.fsum(values)
        except OverflowError as exc:
            raise ValueError("Report aggregate is non-finite") from exc
        if not math.isfinite(value):
            raise ValueError("Report aggregate is non-finite")
        return value

    def grouped(values):
        return {
            key: {
                "trades": len(group),
                "expectancy_r": round(checked_sum(group) / len(group), 4),
            } for key, group in values.items()
        }

    return {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "rule_version": rule_version,
        "audit_file_present": audit_file_present,
        "outcome_file_present": outcome_file_present,
        "outcome_evidence": {**evidence_counts,
            "with_allowed_admission":sum(key in admissions and admissions[key] for key in outcomes),
            "semantics":"CSV-supplied R; supplied metadata validated, not authenticated fills or recalculated net cash"},
        "signals": len(events),
        "approved": sum(eligible.values()),
        "blocked": sum(not value for value in eligible.values()),
        "admission_linked_signals": len(admissions),
        "approval_semantics": "risk-plan and available portfolio/admission gates; not broker execution proof",
        "completed_outcomes": len(completed),
        "grade_counts": dict(Counter(e.get("grade") for e in events)),
        "side_counts": dict(Counter(e.get("side") for e in events)),
        "overall": {
            "total_r": round(checked_sum(pnl), 4),
            "expectancy_r": round(checked_sum(pnl) / len(pnl), 4) if pnl else None,
            "win_rate": round(sum(x > 0 for x in pnl) / len(pnl) * 100, 2) if pnl else None,
        },
        "by_side": grouped(by_side),
        "by_regime": grouped(by_regime),
    }


def _assert_report_destination(output, audit, outcomes):
    """Reject source/lock aliases before an atomic report replacement.

    This protects stable paths, not hostile concurrent filesystem retargeting.
    Hard links are rejected conservatively even though replace unlinks one name.
    """
    ensure_distinct_output(output, audit, outcomes, Path(str(audit) + ".lock"))


def publish_report(audit_path, outcomes_path, output_path):
    audit = resolve_project_path(audit_path)
    outcomes = resolve_project_path(outcomes_path)
    output = resolve_project_path(output_path)
    _assert_report_destination(output, audit, outcomes)
    report = build_report(audit, outcomes)
    _assert_report_destination(output, audit, outcomes)
    atomic_json_write(output, report)
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--audit", default="data/audit_events.jsonl")
    p.add_argument("--outcomes", default="data/demo_outcomes.csv")
    p.add_argument("--output", default="data/demo_report.json")
    args = p.parse_args()
    report = publish_report(args.audit, args.outcomes, args.output)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()