"""Deterministic economic-calendar safety gate."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import csv
import math
from pathlib import Path
from runtime_utils import aware_utc, finite_number, strict_csv_rows


@dataclass(frozen=True)
class NewsEvent:
    time_utc: datetime
    currency: str
    impact: str
    title: str


@dataclass(frozen=True)
class NewsDecision:
    blocked: bool
    reason: str
    event: NewsEvent | None
    minutes_to_event: float | None


class NewsGate:
    def __init__(
        self,
        events=(),
        *,
        currencies=("USD", "BTC"),
        impacts=("HIGH",),
        minutes_before=30,
        minutes_after=30,
    ):
        if not all(finite_number(v) and v >= 0 for v in (minutes_before, minutes_after)):
            raise ValueError("News-gate windows must be finite non-negative numbers")
        try:
            self.before = timedelta(minutes=float(minutes_before))
            self.after = timedelta(minutes=float(minutes_after))
        except (OverflowError, ValueError) as exc:
            raise ValueError("News-gate windows exceed supported duration") from exc
        if ((minutes_before > 0 and self.before == timedelta(0))
                or (minutes_after > 0 and self.after == timedelta(0))):
            raise ValueError("Positive news-gate windows are below datetime precision")

        def filters(values):
            if isinstance(values, (str, bytes)):
                raise ValueError("News-gate currencies and impacts must be non-empty text collections")
            try:
                values = tuple(values)
            except TypeError as exc:
                raise ValueError("News-gate currencies and impacts must be non-empty text collections") from exc
            if not values or any(not isinstance(v, str) or not v.strip() for v in values):
                raise ValueError("News-gate currencies and impacts must be non-empty text collections")
            return {v.strip().upper() for v in values}

        self.currencies = filters(currencies)
        self.impacts = filters(impacts)
        try:
            events = tuple(events)
        except TypeError as exc:
            raise ValueError("News events must be a collection") from exc
        normalized = []
        for event in events:
            if not isinstance(event, NewsEvent):
                raise ValueError("News events must be NewsEvent records")
            when = aware_utc(event.time_utc, "News-event timestamp")
            fields = (event.currency, event.impact, event.title)
            if any(not isinstance(v, str) or not v.strip() for v in fields):
                raise ValueError("News-event currency, impact and title must be non-empty text")
            normalized.append(NewsEvent(when, event.currency.strip().upper(),
                event.impact.strip().upper(), event.title.strip()))
        self.events = sorted(normalized, key=lambda x: x.time_utc)

    @classmethod
    def from_csv(cls, path, *, required=False, **kwargs):
        path = Path(path)
        # Optional research callers retain the historical missing-file behavior.
        # Execution callers must open directly: a separate exists() check can
        # race deletion and incorrectly turn a missing calendar into no events.
        if not required and not path.exists():
            return cls([], **kwargs)
        with path.open(newline="", encoding="utf-8-sig") as handle:
            return cls.from_stream(handle, **kwargs)

    @classmethod
    def from_stream(cls, handle, **kwargs):
        """Parse an already-open text snapshot using the same strict CSV rules."""
        events = []
        reader = strict_csv_rows(handle, "News-calendar CSV")
        try:
            headers = next(reader)
        except StopIteration as exc:
            raise ValueError("News-calendar CSV requires a header") from exc
        headers = [h.strip() for h in headers]
        required = {"time_utc", "currency", "impact", "title"}
        if (any(not h for h in headers) or len(headers) != len(set(headers))
                or not required.issubset(headers)):
            raise ValueError("News-calendar CSV has missing or duplicate headers")
        for line, values in enumerate(reader, 2):
            if not values:  # Empty lines, not incomplete records.
                continue
            if len(values) != len(headers):
                raise ValueError(f"News-calendar CSV row {line} has incorrect width")
            row = dict(zip(headers, values))
            try:
                when = aware_utc(datetime.fromisoformat(
                    row["time_utc"].strip().replace("Z", "+00:00")),
                    "News-calendar timestamp")
            except ValueError as exc:
                raise ValueError(f"News-calendar CSV row {line}: {exc}") from exc
            events.append(NewsEvent(when, row["currency"], row["impact"], row["title"]))
        return cls(events, **kwargs)

    def evaluate(self, as_of: datetime) -> NewsDecision:
        now = aware_utc(as_of, "as_of")
        for event in self.events:
            if event.currency not in self.currencies or event.impact not in self.impacts:
                continue
            # Compare durations instead of overflowing datetime.min/max boundaries.
            delta = event.time_utc - now
            if -self.after <= delta <= self.before:
                minutes = (event.time_utc - now).total_seconds() / 60
                return NewsDecision(
                    True,
                    f"{event.impact} {event.currency} event: {event.title}",
                    event,
                    round(minutes, 2),
                )
        return NewsDecision(False, "No blocking event", None, None)