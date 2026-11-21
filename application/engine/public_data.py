"""Resilient, no-key public Bitcoin market-data aggregation.

This module is deliberately non-blocking: every provider runs behind a background
poller, failures are isolated per source, cached data is bounded by freshness,
and callers always receive a valid status object. It never places orders and
never replaces the broker feed used for sizing or trade geometry.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from threading import Event, Lock, Thread
from concurrent.futures import ThreadPoolExecutor
from typing import Callable
import json
import logging
from decimal import Decimal, localcontext
import math
import random
import time
import urllib.error
import urllib.parse
import urllib.request

from bitcoin_native import BitcoinContext
from context_csv import optional_number
from runtime_utils import (resolve_project_path, strict_json_loads, strict_json_read,
                           atomic_json_write, aware_utc, finite_sum, finite_number)

UTC = timezone.utc
MAX_RESPONSE_BYTES = 2_000_000
OI_PROVIDER_NAMES = frozenset({"binance", "bybit", "okx", "hyperliquid"})
# Two nominal five-minute publication cycles; no future interpolation/backfill.
OI_BASELINE_MAX_LAG = timedelta(minutes=10)


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _num(value):
    """Optional scalar evidence; nonzero conversion loss is never neutral zero."""
    return optional_number(value)


def _optional_notional(size, price):
    """Positive derived notional, unavailable on float overflow/underflow.

    Preserve ordinary float multiplication; do not poison a usable core quote
    because optional enrichment exceeds supported numeric precision/range.
    """
    if size is None or price is None or size <= 0 or price <= 0:
        return None
    result = size * price
    return result if math.isfinite(result) and result > 0 else None


def _optional_scale(value, factor):
    """Keep supported optional scalar products, not Inf or nonzero-to-zero loss."""
    if value is None:
        return None
    result = value * factor
    if not math.isfinite(result) or (result == 0 and value != 0 and factor != 0):
        return None
    return result


def _optional_change_pct(current, reference, *, decimals=None):
    """A missing/invalid baseline or unrepresentable change is unavailable."""
    if current is None or reference is None or current <= 0 or reference <= 0:
        return None
    result = _optional_scale(current / reference - 1, 100)
    return round(result, decimals) if result is not None and decimals is not None else result


def _snapshot_oi_components(snapshot):
    """Positive OI evidence owned by explicitly identified fresh providers."""
    components = {}
    for name, row in snapshot["feeds"].items():
        if (name in OI_PROVIDER_NAMES and row["name"] == name
                and row["status"] == "ONLINE" and row["data"]):
            value = _num(row["data"].get("open_interest_usd"))
            if value is not None and value > 0:
                components[name] = value
    return components


def _validated_oi_components(raw, total):
    """Require attributable positive components and an exactly reconciled sum."""
    if not isinstance(raw, dict) or not raw or not set(raw).issubset(OI_PROVIDER_NAMES):
        raise ValueError("OI history requires an identified provider cohort")
    components = {name: _num(value) for name, value in raw.items()}
    if any(value is None or value <= 0 for value in components.values()):
        raise ValueError("OI history components must be finite and positive")
    aggregate = _num(total)
    if aggregate is None or aggregate <= 0 or finite_sum(components.values(), "OI components") != aggregate:
        raise ValueError("OI history aggregate disagrees with components")
    return components


def _get_json(url: str, timeout: float = 4.0, method="GET", payload=None):
    data = None
    headers = {"User-Agent": "BTCUSD-Super-Agent/1.3 (research-only)"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        if getattr(response, "status", 200) >= 400:
            raise RuntimeError(f"HTTP {response.status}")
        length = response.headers.get("Content-Length")
        if length and int(length) > MAX_RESPONSE_BYTES:
            raise RuntimeError("public-data response exceeds size limit")
        raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise RuntimeError("public-data response exceeds size limit")
        return strict_json_loads(raw.decode("utf-8"), require_object=False)


def _optional_json(url: str, timeout: float = 4.0, method="GET", payload=None):
    """Best-effort enrichment; a failure must not take its provider offline."""
    try:
        return _get_json(url, timeout, method, payload)
    except Exception:
        return None


def _book_imbalance(bids, asks, limit=20):
    """Finite quote-notional imbalance; skip unusable individual levels."""
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 1000:
        raise ValueError("Order-book depth limit must be an integer from 1 to 1000")
    # Float inputs can be finite while their product/sum overflows. Decimal keeps
    # the intermediate notional representable; only the bounded ratio is floated.
    with localcontext() as context:
        context.prec = 40
        def total(rows):
            value = Decimal(0)
            for row in (rows or [])[:limit]:
                try:
                    price, size = _num(row[0]), _num(row[1])
                    if price is not None and size is not None and price > 0 and size > 0:
                        value += Decimal(str(price)) * Decimal(str(size))
                except (TypeError, IndexError, KeyError):
                    continue
            return value
        b, a = total(bids), total(asks)
        return round(float((b-a)/(b+a)), 6) if b+a > 0 else None


def _finite_median(values):
    values = sorted(values)
    if not values:
        return None
    mid = len(values)//2
    if len(values) % 2:
        return values[mid]
    a, b = values[mid-1], values[mid]
    # Same-sign addition can overflow; opposite-sign subtraction can overflow.
    return a + (b-a)/2 if (a >= 0) == (b >= 0) else a/2 + b/2


def _relative_bps(value, reference):
    if value is None or reference is None or value <= 0 or reference <= 0:
        return None
    result = (value/reference-1)*10000
    return result if math.isfinite(result) else None


def _validated_feed_data(raw_data):
    """Own a strict JSON object and validate the core quote surface."""
    data = strict_json_loads(json.dumps(raw_data, allow_nan=False))
    price = _num(data.get("price"))
    if price is None or price <= 0:
        raise ValueError("missing usable price")
    bid, ask = _num(data.get("bid")), _num(data.get("ask"))
    if (any(data.get(k) is not None and _num(data[k]) is None for k in ("bid", "ask"))
            or (bid is not None and bid <= 0) or (ask is not None and ask <= 0)
            or (bid is not None and ask is not None and ask < bid)):
        raise ValueError("invalid public bid/ask")
    # Own/sanitize only known numeric enrichments. Strict serialization above
    # still rejects explicit native NaN/Infinity and corrupt nested payloads.
    for field in ("mark", "index", "funding_rate_8h", "open_interest_usd",
                  "change_24h_pct", "volume_24h_base", "volume_24h_quote",
                  "book_imbalance", "taker_buy_sell_ratio", "iv"):
        if field in data:
            data[field] = _num(data[field])
    return data


@dataclass
class FeedState:
    name: str
    status: str = "WAITING"
    last_success_utc: datetime | None = None
    last_attempt_utc: datetime | None = None
    next_attempt_utc: datetime | None = None
    latency_ms: float | None = None
    consecutive_failures: int = 0
    error: str = ""
    data: dict | None = None

    def public(self, now=None, stale_after_seconds=150):
        # Caller controls fail explicitly; corrupt per-source state must not
        # become ONLINE or poison healthy peers/strict JSON publication.
        now = aware_utc(_now() if now is None else now, "Feed evaluation time")
        if not finite_number(stale_after_seconds) or stale_after_seconds <= 0:
            raise ValueError("Feed freshness threshold must be finite real and positive")
        issues = []
        stamps = {}
        for field in ("last_success_utc", "last_attempt_utc", "next_attempt_utc"):
            value = getattr(self, field)
            try:
                stamps[field] = aware_utc(value, field) if value is not None else None
            except ValueError:
                stamps[field] = None
                issues.append(field + " invalid")
        age = (now-stamps["last_success_utc"]).total_seconds() if stamps["last_success_utc"] is not None else None
        status = self.status
        if not isinstance(status, str) or status not in {"WAITING", "DISABLED", "ONLINE", "OFFLINE", "STALE"}:
            status = "OFFLINE"
            issues.append("feed status invalid")
        name_valid = isinstance(self.name, str) and bool(self.name.strip())
        name = self.name if name_valid else "invalid-feed"
        if not name_valid:
            issues.append("feed name invalid")
        latency = self.latency_ms
        if latency is not None and (not finite_number(latency) or latency < 0):
            latency = None
            issues.append("feed latency invalid")
        failures = self.consecutive_failures
        if not isinstance(failures, int) or isinstance(failures, bool) or not 0 <= failures <= 1_000_000:
            failures = None
            issues.append("feed failure counter invalid")
        error = self.error if isinstance(self.error, str) else ""
        if not isinstance(self.error, str):
            issues.append("feed error metadata invalid")
        data = {}
        try:
            if self.data is not None and not (isinstance(self.data, dict) and not self.data):
                data = _validated_feed_data(self.data)
            elif status == "ONLINE":
                raise ValueError("ONLINE feed has no data")
        except (TypeError, ValueError, OverflowError, RecursionError):
            issues.append("feed payload invalid")
        if issues:
            status = "OFFLINE"
        elif status == "ONLINE" and (age is None or age < -2 or age > stale_after_seconds):
            status = "STALE"
        return {
            "name": name, "status": status,
            **{field: _iso(value) for field, value in stamps.items()},
            "age_seconds": round(age, 1) if age is not None else None,
            "latency_ms": float(latency) if latency is not None else None,
            "consecutive_failures": failures,
            "error": "; ".join([error, *issues]) if error else "; ".join(issues),
            "data": data,
        }


class Provider:
    def __init__(self, name: str, poll: Callable[[float], dict], interval=30.0):
        if (not isinstance(name, str) or not name.strip() or not callable(poll)
                or not finite_number(interval) or interval <= 0):
            raise ValueError("Provider name, poller, and interval must be valid")
        try:
            duration = timedelta(seconds=float(interval))
            if duration <= timedelta(0):
                raise ValueError("Provider interval is below clock precision")
        except (ValueError, OverflowError) as exc:
            raise ValueError("Provider interval exceeds supported duration precision/range") from exc
        self.name = name.strip()
        self.poll = poll
        self.interval = float(interval)


def _coinbase(timeout):
    d = _get_json(
        "https://api.coinbase.com/api/v3/brokerage/market/products/BTC-USD/ticker?limit=1",
        timeout,
    )
    trades = d.get("trades") or []
    price = _num(d.get("price"))
    if price is None and trades:
        price = _num(trades[0].get("price"))
    book=_optional_json("https://api.coinbase.com/api/v3/brokerage/market/product_book?product_id=BTC-USD&limit=20",timeout) or {}
    pb=book.get("pricebook") or {}
    return {"kind": "spot", "symbol": "BTC-USD", "price": price,
            "bid": _num(d.get("best_bid")), "ask": _num(d.get("best_ask")),
            "book_imbalance":_book_imbalance(
                [[x.get("price"),x.get("size")] for x in pb.get("bids",[])],
                [[x.get("price"),x.get("size")] for x in pb.get("asks",[])])}


def _kraken(timeout):
    d = _get_json("https://api.kraken.com/0/public/Ticker?pair=XBTUSD", timeout)
    if d.get("error"):
        raise RuntimeError(str(d["error"]))
    row = next(iter((d.get("result") or {}).values()))
    book=_optional_json("https://api.kraken.com/0/public/Depth?pair=XBTUSD&count=20",timeout) or {}
    brow=next(iter((book.get("result") or {}).values()),{})
    op=_num(row.get("o")); last=_num(row["c"][0])
    return {"kind": "spot", "symbol": "XBTUSD", "price": last,
            "bid": _num(row["b"][0]), "ask": _num(row["a"][0]),
            "change_24h_pct":_optional_change_pct(last, op, decimals=4),
            "volume_24h_base":_num(row.get("v",[None,None])[-1]),
            "book_imbalance":_book_imbalance(brow.get("bids"),brow.get("asks"))}


def _binance(timeout):
    spot = _get_json("https://api.binance.com/api/v3/ticker/bookTicker?symbol=BTCUSDT", timeout)
    perp = _get_json("https://fapi.binance.com/fapi/v1/premiumIndex?symbol=BTCUSDT", timeout)
    oi = _get_json("https://fapi.binance.com/fapi/v1/openInterest?symbol=BTCUSDT", timeout)
    stats=_optional_json("https://api.binance.com/api/v3/ticker/24hr?symbol=BTCUSDT",timeout) or {}
    book=_optional_json("https://api.binance.com/api/v3/depth?symbol=BTCUSDT&limit=20",timeout) or {}
    taker=_optional_json("https://fapi.binance.com/futures/data/takerlongshortRatio?symbol=BTCUSDT&period=5m&limit=1",timeout) or []
    mark = _num(perp.get("markPrice")); index = _num(perp.get("indexPrice"))
    oi_base = _num(oi.get("openInterest"))
    bid, ask = _num(spot.get("bidPrice")), _num(spot.get("askPrice"))
    if bid is None or ask is None or bid <= 0 or ask <= 0 or ask < bid:
        raise ValueError("invalid public bid/ask")
    midpoint = (bid + ask) / 2
    if not math.isfinite(midpoint):
        midpoint = _finite_median([bid, ask])
    return {"kind": "spot+perp", "symbol": "BTCUSDT",
            "price": midpoint,
            "bid": bid, "ask": ask,
            "mark": mark, "index": index, "funding_rate_8h": _num(perp.get("lastFundingRate")),
            "open_interest_usd": _optional_notional(oi_base, mark),
            "change_24h_pct":_num(stats.get("priceChangePercent")),
            "volume_24h_quote":_num(stats.get("quoteVolume")),
            "book_imbalance":_book_imbalance(book.get("bids"),book.get("asks")),
            "taker_buy_sell_ratio":_num(taker[0].get("buySellRatio")) if taker else None}


def _bybit(timeout):
    d = _get_json("https://api.bybit.com/v5/market/tickers?category=linear&symbol=BTCUSDT", timeout)
    if d.get("retCode") not in (None, 0):
        raise RuntimeError(d.get("retMsg") or str(d.get("retCode")))
    row = (d.get("result", {}).get("list") or [])[0]
    book=_optional_json("https://api.bybit.com/v5/market/orderbook?category=linear&symbol=BTCUSDT&limit=50",timeout) or {}
    bdata=book.get("result") or {}
    mark = _num(row.get("markPrice")); index = _num(row.get("indexPrice"))
    oi_usd = _num(row.get("openInterestValue"))
    if oi_usd is None:
        oi_base = _num(row.get("openInterest")); oi_usd = _optional_notional(oi_base, mark)
    return {"kind": "perp", "symbol": "BTCUSDT", "price": _num(row.get("lastPrice")),
            "bid": _num(row.get("bid1Price")), "ask": _num(row.get("ask1Price")),
            "mark": mark, "index": index, "funding_rate_8h": _num(row.get("fundingRate")),
            "open_interest_usd": oi_usd,
            "change_24h_pct":_optional_scale(_num(row.get("price24hPcnt")), 100),
            "volume_24h_quote":_num(row.get("turnover24h")),
            "book_imbalance":_book_imbalance(bdata.get("b"),bdata.get("a"))}


def _okx(timeout):
    tick = _get_json("https://www.okx.com/api/v5/market/ticker?instId=BTC-USDT-SWAP", timeout)
    fund = _get_json("https://www.okx.com/api/v5/public/funding-rate?instId=BTC-USDT-SWAP", timeout)
    oi = _get_json("https://www.okx.com/api/v5/public/open-interest?instId=BTC-USDT-SWAP", timeout)
    book=_optional_json("https://www.okx.com/api/v5/market/books?instId=BTC-USDT-SWAP&sz=50",timeout) or {}
    row = (tick.get("data") or [])[0]; fr = (fund.get("data") or [{}])[0]; orow = (oi.get("data") or [{}])[0]
    bdata=(book.get("data") or [{}])[0]
    mark = _num(fr.get("markPx")) or _num(row.get("last")); index = _num(fr.get("indexPx"))
    return {"kind": "perp", "symbol": "BTC-USDT-SWAP", "price": _num(row.get("last")),
            "bid": _num(row.get("bidPx")), "ask": _num(row.get("askPx")),
            "mark": mark, "index": index, "funding_rate_8h": _num(fr.get("fundingRate")),
            "open_interest_usd": _num(orow.get("oiUsd")),
            "change_24h_pct":_optional_change_pct(_num(row.get("last")), _num(row.get("open24h"))),
            "volume_24h_quote":_num(row.get("volCcy24h")),
            "book_imbalance":_book_imbalance(bdata.get("bids"),bdata.get("asks"))}


def _deribit(timeout):
    d = _get_json("https://www.deribit.com/api/v2/public/ticker?instrument_name=BTC-PERPETUAL", timeout)
    row = d.get("result") or {}
    return {"kind": "perp", "symbol": "BTC-PERPETUAL", "price": _num(row.get("last_price")),
            "bid": _num(row.get("best_bid_price")), "ask": _num(row.get("best_ask_price")),
            "mark": _num(row.get("mark_price")), "index": _num(row.get("index_price")),
            "funding_rate_8h": _num(row.get("funding_8h")), "open_interest_usd": None,
            "iv": _num(row.get("mark_iv")),
            "change_24h_pct":_num((row.get("stats") or {}).get("price_change")),
            "volume_24h_quote":_num((row.get("stats") or {}).get("volume_usd"))}


def _hyperliquid(timeout):
    d = _get_json("https://api.hyperliquid.xyz/info", timeout, "POST", {"type": "metaAndAssetCtxs"})
    meta, contexts = d
    universe = meta.get("universe") or []
    index = next(i for i, x in enumerate(universe) if x.get("name") == "BTC")
    row = contexts[index]
    mark = _num(row.get("markPx")); oracle = _num(row.get("oraclePx"))
    oi_base = _num(row.get("openInterest"))
    prev=_num(row.get("prevDayPx"))
    return {"kind": "perp", "symbol": "BTC", "price": mark, "mark": mark,
            "index": oracle, "funding_rate_8h": _num(row.get("funding")),
            "open_interest_usd": _optional_notional(oi_base, mark),
            "change_24h_pct":_optional_change_pct(mark, prev, decimals=4),
            "volume_24h_quote":_num(row.get("dayNtlVlm"))}


DEFAULT_PROVIDERS = (
    Provider("coinbase", _coinbase, 20),
    Provider("kraken", _kraken, 20),
    Provider("binance", _binance, 30),
    Provider("bybit", _bybit, 30),
    Provider("okx", _okx, 30),
    Provider("deribit", _deribit, 45),
    Provider("hyperliquid", _hyperliquid, 30),
)


class PublicDataHub:
    """Background public-data service with isolated failures and MT5-safe fallback."""
    def __init__(self, enabled=True, timeout=4.0, cache_path="data/public_market_cache.json",
                 history_path="data/public_market_history.jsonl", providers=None):
        self.enabled = bool(enabled)
        if not finite_number(timeout) or timeout <= 0:
            raise ValueError("Public-data timeout must be finite and positive")
        self.timeout = max(1.0, float(timeout))
        self.cache_path = resolve_project_path(cache_path)
        self.history_path = resolve_project_path(history_path)
        self.providers = tuple(
            DEFAULT_PROVIDERS if providers is None else providers
        )
        names = [provider.name for provider in self.providers]
        if len(names) != len(set(names)):
            raise ValueError("Public-data provider names must be unique")
        self.states = {p.name: FeedState(p.name, "WAITING" if self.enabled else "DISABLED")
                       for p in self.providers}
        self._lock = Lock(); self._stop = Event(); self._thread = None
        self._lifecycle_lock = Lock()
        self._executor = None
        # Round 76: once stop() runs, _pool() must refuse to create a new
        # executor — otherwise a scheduler blocked on the lifecycle lock can
        # resurrect a pool after stop completed and leak it.
        self._stopped = False
        self._last_history_write = None
        self._load_cache()

    def _pool(self):
        """One hub-owned executor, reused across refresh cycles (Round 75).

        Previously every refresh created and destroyed a ThreadPoolExecutor.
        The pool is created lazily under the lifecycle lock and shut down by
        stop(). Round 76: returns None once stop() has run, so a caller that
        was blocked on the lifecycle lock cannot resurrect (and leak) a pool
        after stop completed; start() clears the stopped flag again.
        """
        with self._lifecycle_lock:
            if self._stopped:
                return None
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=max(1, min(7, len(self.providers))),
                    thread_name_prefix="btc-feed")
            return self._executor

    def start(self):
        with self._lifecycle_lock:
            if not self.enabled or (self._thread and self._thread.is_alive()):
                return
            # Reuse only after the prior worker has exited. Clearing an event
            # while a slow old worker is alive would revive two schedulers.
            self._stop.clear()
            self._stopped = False
            self._thread = Thread(target=self._run, name="btc-public-data", daemon=True)
            self._thread.start()

    def stop(self):
        # Round 76: mark stopped and capture the thread under the lock, but
        # join WITHOUT holding it — a scheduler blocked entering _pool()
        # during the join must find _stopped set when it finally gets in.
        with self._lifecycle_lock:
            self._stop.set()
            self._stopped = True
            thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=2)
        with self._lifecycle_lock:
            if self._executor is not None:
                self._executor.shutdown(wait=False)
                self._executor = None

    def refresh_once(self):
        """Poll every provider concurrently and always return a status snapshot."""
        if not self.enabled:
            return self.snapshot()
        pool = self._pool()
        if pool is None:
            return self.snapshot()
        try:
            list(pool.map(self._poll_one, self.providers))
        except RuntimeError:
            # stop() shut the pool down between _pool() and map(); the
            # contract is to return a snapshot, not to raise.
            return self.snapshot()
        self._persist_cache()
        self._write_history_if_due()
        return self.snapshot()

    def _run(self):
        # Provider requests run concurrently so one blocked regional endpoint
        # cannot delay healthy sources. Any scheduler error is contained and
        # retried; it is never allowed to propagate into the scanner.
        while not self._stop.is_set():
            try:
                now = _now(); due = []
                with self._lock:
                    for p in self.providers:
                        state = self.states[p.name]
                        if state.next_attempt_utc is None or state.next_attempt_utc <= now:
                            due.append(p)
                if not due:
                    self._stop.wait(0.5); continue
                pool = self._pool()
                if pool is None:
                    break  # stop() ran; do not resurrect the pool.
                list(pool.map(self._poll_one, due))
                self._persist_cache()
                self._write_history_if_due()
            except Exception:
                self._stop.wait(1.0)

    def _poll_one(self, provider):
        started = time.monotonic(); attempted = _now()
        try:
            raw_data = provider.poll(self.timeout)
            data = _validated_feed_data(raw_data)
            finished = _now()
            with self._lock:
                s = self.states[provider.name]
                s.status="ONLINE"; s.last_attempt_utc=attempted; s.last_success_utc=finished
                s.latency_ms=round((time.monotonic()-started)*1000,1); s.consecutive_failures=0
                s.error=""; s.data=data
                s.next_attempt_utc=finished+timedelta(seconds=provider.interval)
        except Exception as exc:
            with self._lock:
                s=self.states[provider.name]; s.status="OFFLINE"; s.last_attempt_utc=attempted
                s.consecutive_failures = min(s.consecutive_failures + 1, 1_000_000); s.error=f"{type(exc).__name__}: {str(exc)[:180]}"
                backoff=min(300.0, provider.interval*(2**min(s.consecutive_failures-1,4)))
                s.next_attempt_utc=_now()+timedelta(seconds=backoff+random.uniform(0,3))

    def snapshot(self, broker_price=None):
        now=_now()
        with self._lock:
            feeds={name:state.public(now) for name,state in self.states.items()}
        fresh=[x for x in feeds.values() if x["status"]=="ONLINE" and x["data"]]
        spot_prices=[_num(x["data"].get("price")) for x in fresh
                     if x["data"].get("kind") in ("spot","spot+perp")]
        all_prices=[_num(x["data"].get("price")) for x in fresh]
        spot_prices=[x for x in spot_prices if x]; all_prices=[x for x in all_prices if x]
        reference=_finite_median(spot_prices or all_prices)
        broker=_num(broker_price)
        deviation=_relative_bps(broker, reference)
        funding=[_num(x["data"].get("funding_rate_8h")) for x in fresh]
        funding=[x for x in funding if x is not None]
        basis=[]
        for x in fresh:
            mark=_num(x["data"].get("mark")); index=_num(x["data"].get("index"))
            relative = _relative_bps(mark, index)
            if relative is not None: basis.append(relative)
        return {"mode":"OPTIONAL_NON_BLOCKING" if self.enabled else "DISABLED",
                "generated_utc":_iso(now), "online":len(fresh), "total":len(feeds),
                "reference_price":round(reference,2) if reference else None,
                "broker_deviation_bps":round(deviation,2) if deviation is not None else None,
                "median_funding_rate_8h":_finite_median(funding),
                "median_perp_basis_bps":round(_finite_median(basis),2) if basis else None,
                "feeds":feeds}

    def bitcoin_context(self):
        return self._context_from_snapshot(self.snapshot())

    def _context_from_snapshot(self, snap):
        """Use one evaluated snapshot for timestamp, totals and provider cohort."""
        stamp = aware_utc(datetime.fromisoformat(snap["generated_utc"]), "Snapshot time")
        fresh=[x for x in snap["feeds"].values()
               if x["status"]=="ONLINE" and x["data"]]
        funding=[_num(x["data"].get("funding_rate_8h")) for x in fresh]
        funding=[x for x in funding if x is not None]
        components = _snapshot_oi_components(snap)
        basis=snap.get("median_perp_basis_bps")
        if not funding and not components and basis is None: return None
        try:
            total_oi=finite_sum(components.values(), "Public open interest") if components else None
        except ValueError:
            total_oi=None
        change=self._oi_change_24h(total_oi, components, as_of=stamp)
        return BitcoinContext(stamp, _finite_median(funding),
                              total_oi, change, basis, source="public-no-key-median")

    def _oi_change_24h(self, current, components=None, *, as_of=None):
        """Approximate 24h change only for timely, identical provider cohorts.

        Legacy aggregate-only rows cannot establish comparability. Select the
        latest eligible UTC instant first; corruption, cohort mismatch or
        conflicting evidence at that instant never falls back to older rows.
        """
        try:
            current_components = _validated_oi_components(components, current)
            cutoff = aware_utc(_now() if as_of is None else as_of, "OI evaluation time")
            target = cutoff - timedelta(hours=24)
            earliest = target - OI_BASELINE_MAX_LAG
            candidates = []
            for line in self.history_path.read_text(encoding="utf-8").splitlines()[-1000:]:
                row = strict_json_loads(line)
                try:
                    when = aware_utc(datetime.fromisoformat(row["time_utc"]), "History timestamp")
                except (ValueError, TypeError, KeyError):
                    continue
                if earliest <= when <= target:
                    candidates.append((when, row))
            if not candidates:
                return None
            selected = max(when for when, _ in candidates)
            evidence = []
            for when, row in candidates:
                if when != selected:
                    continue
                if type(row.get("history_schema_version")) is not int or row["history_schema_version"] != 2:
                    return None
                baseline = _validated_oi_components(row.get("oi_components_usd"), row.get("open_interest_usd"))
                if set(baseline) != set(current_components):
                    return None
                evidence.append(baseline)
            if any(row != evidence[0] for row in evidence[1:]):
                return None
            change = _relative_bps(_num(current), finite_sum(evidence[0].values(), "OI baseline"))
            return round(change/100, 3) if change is not None else None
        except Exception:
            # Optional evidence failures do not disable valid current quotes.
            return None

    def _write_history_if_due(self):
        now=_now()
        if self._last_history_write and now-self._last_history_write<timedelta(minutes=5): return
        snap=self.snapshot(); ctx=self._context_from_snapshot(snap)
        row={"time_utc":snap["generated_utc"],"reference_price":snap.get("reference_price"),
             "online":snap.get("online"),"open_interest_usd":ctx.open_interest_usd if ctx else None,
             "funding_rate_8h":ctx.funding_rate_8h if ctx else None,
             "perp_basis_bps":ctx.perp_basis_bps if ctx else None,
             "history_schema_version":2,"oi_components_usd":_snapshot_oi_components(snap)}
        try:
            self.history_path.parent.mkdir(parents=True,exist_ok=True)
            with self.history_path.open("a",encoding="utf-8") as f:f.write(json.dumps(row,allow_nan=False)+"\n")
            self._last_history_write=now
        except OSError: pass

    def _persist_cache(self):
        try:
            atomic_json_write(self.cache_path, self.snapshot())
        except (OSError, ValueError, TypeError) as exc:
            logging.getLogger(__name__).warning("Public cache publication failed: %s", exc)

    def _load_cache(self):
        try:
            d = strict_json_read(self.cache_path)
            feeds = d.get("feeds", {})
            if not isinstance(feeds, dict):
                raise ValueError("Public cache feeds must be an object")
            pending = []
            for name, row in feeds.items():
                if name not in self.states:
                    continue
                if not isinstance(row, dict) or not isinstance(row.get("data"), dict):
                    raise ValueError("Public cache feed data must be an object")
                if not row["data"]:
                    continue
                stamp = row.get("last_success_utc")
                if not isinstance(stamp, str):
                    continue
                try:
                    parsed = aware_utc(datetime.fromisoformat(stamp), "Public cache timestamp")
                except ValueError:
                    continue
                pending.append((name, parsed, row["data"]))
            # Validate the full cache before adopting any record. Cached state
            # remains STALE and never becomes current merely by loading it.
            for name, parsed, data in pending:
                s = self.states[name]
                s.last_success_utc = parsed
                s.data = data
                s.status = "STALE"
                s.error = "cached; awaiting refresh"
        except (OSError, ValueError, TypeError):
            pass


def merge_context(primary: BitcoinContext | None, fallback: BitcoinContext | None):
    """Prefer primary fields; only selected evidence contributes metadata.

    The timestamp is the latest contributing observation's availability, not
    a claim that mixed-age fields are synchronous or uniformly fresh. Input
    feeds remain responsible for their freshness/point-in-time validation.
    Empty source-only records do not constitute numeric context evidence.
    """
    if any(record is not None and not isinstance(record, BitcoinContext)
           for record in (primary, fallback)):
        raise ValueError("Context merge inputs must be BitcoinContext records or None")
    fields=("funding_rate_8h","open_interest_usd","oi_change_pct_24h","perp_basis_bps",
            "long_liquidations_usd_1h","short_liquidations_usd_1h","etf_net_flow_usd_1d",
            "cme_gap_low","cme_gap_high")
    values = {}
    primary_used = fallback_used = False
    for name in fields:
        preferred = getattr(primary, name) if primary is not None else None
        if preferred is not None:
            values[name] = preferred
            primary_used = True
        else:
            alternative = getattr(fallback, name) if fallback is not None else None
            values[name] = alternative
            if alternative is not None:
                fallback_used = True
    if not primary_used and not fallback_used:
        return None
    if not fallback_used:
        return primary
    if not primary_used:
        return fallback
    sources = list(dict.fromkeys(source for source in (primary.source, fallback.source) if source))
    return BitcoinContext(max(primary.time_utc, fallback.time_utc), **values,
                          source=";".join(sources))
