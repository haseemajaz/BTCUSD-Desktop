"""
backtest.py — Historical Backtest Engine for BTCUSD
Replays all strategies on real MT5 data.
No fake predictions — only what actually happened.
Run: python backtest.py
Results saved to: backtest_results.json
"""

import math
import numpy as np
import pandas as pd
from datetime import datetime
from dataclasses import dataclass, asdict
import pathlib
from decimal import Decimal, InvalidOperation
from numbers import Real
from runtime_utils import atomic_json_write, finite_number, finite_float
from data_manager import TIMEFRAME_MINUTES, assert_usable, inspect_quality, normalize_ohlc

from patterns import scan_all, Direction

try:
    from mt5_feed import MT5Feed
    MT5_AVAILABLE = True
except ImportError:
    MT5_AVAILABLE = False


RESULTS_FILE = pathlib.Path(__file__).parent / "backtest_results.json"


def _legacy_control(value, label):
    """Retain supported numeric text/Decimal/Real, not arbitrary coercion.

    Nonzero conversion loss rejects; later arithmetic/report rounding has its
    own policy. This is intentionally scoped to legacy backtest controls.
    """
    if isinstance(value, bool) or not isinstance(value, (Real, Decimal, str)):
        raise ValueError(f"{label} must be numeric, not a boolean or coerced object")
    if isinstance(value, Real):
        if not finite_number(value):
            raise ValueError(f"{label} is out of range: finite numeric value required")
        return finite_float(value, label)
    try:
        parsed = Decimal(value) if isinstance(value, str) else value
        if not parsed.is_finite():
            raise ValueError(f"{label} is out of range: finite numeric value required")
        result = float(parsed)
        if not math.isfinite(result):
            raise ValueError(f"{label} is out of range: finite numeric value required")
        if result == 0 and parsed != 0:
            raise ValueError(f"{label} underflows supported float precision")
        return result
    except (InvalidOperation, TypeError, OverflowError) as exc:
        raise ValueError(f"{label} must be a representable numeric value") from exc


# ─────────────────────────────────────────────────────────────
#  Trade record
# ─────────────────────────────────────────────────────────────

@dataclass
class BacktestTrade:
    id:            int
    strategy:      str         # pattern name
    ptype:         str         # CHART/CANDLE/SMC/etc
    direction:     str         # BUY/SELL
    timeframe:     str
    entry:         float
    stop_loss:     float
    take_profit:   float
    rr:            float
    confidence:    float
    bar_index:     int         # which bar in history
    timestamp:     str
    # Outcome (filled after simulation)
    outcome:       str = "pending"   # win / loss / expired / be
    exit_price:    float = 0.0
    exit_bar:      int = 0
    pnl_r:         float = 0.0       # profit in R multiples
    bars_held:     int = 0
    max_adverse:   float = 0.0       # worst drawdown during trade
    max_favorable: float = 0.0       # best unrealized profit

    def to_dict(self):
        return asdict(self)


# ─────────────────────────────────────────────────────────────
#  Market regime detector
# ─────────────────────────────────────────────────────────────

def detect_regime(df: pd.DataFrame) -> dict:
    """
    Identify current market regime:
    TRENDING_UP / TRENDING_DOWN / RANGING / VOLATILE / BREAKOUT
    This filters which strategies work best RIGHT NOW.
    """
    df = normalize_ohlc(df)
    # Regime labels influence research routing, so incomplete or malformed
    # history must not be converted into a plausible-looking neutral label.
    assert_usable(inspect_quality(df, _infer_timeframe(df)))
    if len(df) < 50:
        raise ValueError("Regime detection requires at least 50 closed bars")
    c = df["Close"].astype(float)
    h = df["High"]
    l = df["Low"]

    # ATR-based volatility
    tr = pd.concat([h-l, (h-c.shift()).abs(), (l-c.shift()).abs()], axis=1).max(axis=1)
    atr_series = tr.rolling(14).mean()
    atr14 = float(atr_series.iloc[-1])
    atr50 = float(tr.rolling(50).mean().iloc[-1])
    vol_ratio = atr14 / atr50 if atr50 > 0 else 1.0

    # EMA trend
    ema21  = float(c.ewm(span=21,  adjust=False).mean().iloc[-1])
    ema50  = float(c.ewm(span=50,  adjust=False).mean().iloc[-1])
    ema200 = float(c.ewm(span=200, adjust=False).mean().iloc[-1])
    cur    = float(c.iloc[-1])
    atr_pct = atr14 / cur * 100
    valid_atr = atr_series.dropna().tail(252)
    atr_percentile = float((valid_atr <= atr14).mean() * 100)

    # ADX
    dm_p = (df["High"].diff()).clip(lower=0)
    dm_n = (-df["Low"].diff()).clip(lower=0)
    dm_p[dm_p < dm_n] = 0; dm_n[dm_n < dm_p] = 0
    tr14  = tr.rolling(14).mean()
    dip   = (dm_p.rolling(14).mean() / tr14 * 100).replace([np.inf,-np.inf], 0)
    din   = (dm_n.rolling(14).mean() / tr14 * 100).replace([np.inf,-np.inf], 0)
    dx    = (abs(dip-din) / (dip+din+1e-9) * 100)
    adx   = float(dx.rolling(14).mean().iloc[-1])

    # Bollinger band width
    sma20 = c.rolling(20).mean()
    std20 = c.rolling(20).std()
    bw    = float(((sma20 + 2*std20 - (sma20 - 2*std20)) / sma20).iloc[-1])

    # Recent range tightness
    recent_rng = float(h.tail(20).max() - l.tail(20).min())
    avg_rng    = float((h - l).rolling(50).mean().iloc[-1])
    range_pct  = recent_rng / (avg_rng * 20) if avg_rng > 0 else 1.0

    # Determine regime
    metrics = (
        atr14, atr50, vol_ratio, atr_pct, atr_percentile, ema21, ema50,
        ema200, cur, adx, bw, recent_rng, avg_rng, range_pct,
    )
    if not all(math.isfinite(value) for value in metrics):
        raise ValueError("Regime metrics contain non-finite values")

    # Volatility is scale-normalized. An absolute BTC dollar ATR threshold
    # changes meaning as the asset price changes.
    if vol_ratio > 1.6 or (atr_percentile >= 90 and vol_ratio > 1.15):
        regime = "VOLATILE"
        desc   = f"High volatility (ATR={atr14:.0f}, {vol_ratio:.1f}x avg). Widen SL or sit out. News likely."
        best_strategies  = ["Stop-Hunt Reversal"]
        avoid_strategies = ["EMA Trend Continuation", "S/R Flip Retest"]
        confidence_adj   = -10

    elif adx > 28 and ema21 > ema50 > ema200 and cur > ema21:
        regime = "TRENDING_UP"
        desc   = f"Strong uptrend confirmed. ADX={adx:.0f}, EMAs aligned bullish. Trade longs only."
        best_strategies  = ["EMA Trend Continuation", "Consolidation Breakout", "S/R Flip Retest"]
        avoid_strategies = ["Stop-Hunt Reversal"]
        confidence_adj   = +8

    elif adx > 28 and ema21 < ema50 < ema200 and cur < ema21:
        regime = "TRENDING_DOWN"
        desc   = f"Strong downtrend confirmed. ADX={adx:.0f}, EMAs aligned bearish. Trade shorts only."
        best_strategies  = ["EMA Trend Continuation", "Consolidation Breakout", "S/R Flip Retest"]
        avoid_strategies = ["Stop-Hunt Reversal"]
        confidence_adj   = +8

    elif adx < 20 and bw < 0.025:
        regime = "RANGING"
        desc   = f"Ranging/consolidation. ADX={adx:.0f}, BB width={bw:.3f}. Breakout imminent — wait."
        best_strategies  = ["Consolidation Breakout", "Stop-Hunt Reversal"]
        avoid_strategies = ["EMA Trend Continuation"]
        confidence_adj   = -5

    elif bw > 0.04 and vol_ratio > 1.2:
        regime = "BREAKOUT"
        desc   = f"Volatility expanding. BB width={bw:.3f}. Breakout in progress — follow momentum."
        best_strategies  = ["Consolidation Breakout", "EMA Trend Continuation"]
        avoid_strategies = []
        confidence_adj   = +5

    else:
        regime = "NEUTRAL"
        desc   = f"No clear regime. ADX={adx:.0f}. Use all strategies but reduce size."
        best_strategies  = []
        avoid_strategies = []
        confidence_adj   = 0

    return {
        "regime":           regime,
        "description":      desc,
        "adx":              round(adx, 1),
        "atr":              round(atr14, 1),
        "atr_pct":          round(atr_pct, 4),
        "atr_percentile":   round(atr_percentile, 1),
        "vol_ratio":        round(vol_ratio, 2),
        "bb_width":         round(bw, 4),
        "best_strategies":  best_strategies,
        "avoid_strategies": avoid_strategies,
        "confidence_adj":   confidence_adj,
        "ema21":            round(ema21, 2),
        "ema50":            round(ema50, 2),
        "ema200":           round(ema200, 2),
    }


def _infer_timeframe(df: pd.DataFrame) -> str:
    """Infer a supported constant timeframe for legacy research validation."""
    if not isinstance(df.index, pd.DatetimeIndex) or len(df.index) < 2:
        raise ValueError("Cannot infer timeframe from fewer than two timestamps")
    if df.index.has_duplicates or not df.index.is_monotonic_increasing:
        raise ValueError("Backtest timestamps must be unique and chronological")
    diffs = df.index.to_series().diff().dropna()
    if diffs.empty or diffs.nunique() != 1:
        raise ValueError("Backtest history must use one constant timeframe")
    minutes = float(diffs.iloc[0] / pd.Timedelta(1, unit='min'))
    for name, configured in TIMEFRAME_MINUTES.items():
        if math.isclose(minutes,configured,rel_tol=0,abs_tol=1e-9):
            return name
    raise ValueError(f"Unsupported backtest interval: {minutes} minutes")


# ─────────────────────────────────────────────────────────────
#  Confluence scorer
# ─────────────────────────────────────────────────────────────

def confluence_score(signals: list, direction: str) -> dict:
    """
    Score how many INDEPENDENT signals confirm a direction.
    More independent sources = higher real confidence.
    Returns score 0-10 and breakdown.
    """
    # Categories of confirmation (each category counts ONCE max — prevents double-counting same indicator type)
    categories = {
        "trend_ema":    False,  # EMA stack / EMA cross
        "momentum":     False,  # RSI / MACD / Stoch
        "structure":    False,  # CHoCH / BOS / market structure
        "candle":       False,  # Candle pattern
        "sr_level":     False,  # Near S/R or round number
        "volume":       False,  # OBV / Volume spike / VWAP
        "session":      False,  # London/NY session
        "ote_fvg_ob":   False,  # OTE / FVG / Order Block
        "bill_williams": False, # Alligator / AO
        "strategy":     False,  # One of the 4 playbook strategies
    }

    matched_dir = [s for s in signals if
                   (direction == "BUY"  and s.direction == Direction.BULLISH) or
                   (direction == "SELL" and s.direction == Direction.BEARISH)]

    reasons = []
    for s in matched_dir:
        n = s.name.lower()
        t = s.ptype.value

        if not categories["strategy"] and any(k in n for k in ["resistance-flip","support-flip","consolidation breakout","ema trend pullback","stop-hunt reversal"]):
            categories["strategy"] = True; reasons.append(f"Playbook strategy: {s.name}")

        if not categories["trend_ema"] and any(k in n for k in ["ema stack","ema bullish","ema bearish","ema cross","ema 8/21"]):
            categories["trend_ema"] = True; reasons.append(f"EMA trend confirmed: {s.name}")

        if not categories["momentum"] and any(k in n for k in ["rsi","macd","stoch","cci","adx"]):
            categories["momentum"] = True; reasons.append(f"Momentum indicator: {s.name}")

        if not categories["structure"] and any(k in n for k in ["choch","bos","market structure","bullish structure","bearish structure"]):
            categories["structure"] = True; reasons.append(f"Market structure: {s.name}")

        if not categories["candle"] and t == "CANDLE":
            categories["candle"] = True; reasons.append(f"Candle signal: {s.name}")

        if not categories["sr_level"] and (t == "SR" or "round number" in n or "resistance" in n or "support" in n):
            categories["sr_level"] = True; reasons.append(f"S/R level: {s.name}")

        if not categories["volume"] and any(k in n for k in ["obv","vwap","volume spike","mfi"]):
            categories["volume"] = True; reasons.append(f"Volume confirmation: {s.name}")

        if not categories["session"] and t == "SESSION":
            categories["session"] = True; reasons.append(f"Session quality: {s.name}")

        if not categories["ote_fvg_ob"] and any(k in n for k in ["ote zone","order block","fvg","fair value"]):
            categories["ote_fvg_ob"] = True; reasons.append(f"ICT confluence: {s.name}")

        if not categories["bill_williams"] and any(k in n for k in ["alligator eating","ao zero"]):
            categories["bill_williams"] = True; reasons.append(f"Bill Williams: {s.name}")

    score = sum(1 for v in categories.values() if v)
    # Normalize to 0-100
    pct  = round(score / len(categories) * 100)

    if score >= 7:
        grade = "A+"
        action = "HIGH CONFLUENCE — Take the trade at full size"
    elif score >= 5:
        grade = "A"
        action = "GOOD CONFLUENCE — Trade at normal size"
    elif score >= 3:
        grade = "B"
        action = "MODERATE — Trade at reduced size (50%)"
    elif score >= 2:
        grade = "C"
        action = "WEAK — Wait for more confirmation"
    else:
        grade = "F"
        action = "DO NOT TRADE — Not enough confluence"

    return {
        "score":      score,
        "max_score":  len(categories),
        "pct":        pct,
        "grade":      grade,
        "action":     action,
        "reasons":    reasons,
        "categories": categories,
    }


# ─────────────────────────────────────────────────────────────
#  Backtester
# ─────────────────────────────────────────────────────────────

class Backtester:
    """
    Walk-forward backtest on real MT5 historical data.
    Uses the exact same pattern detection as the live scanner.
    """

    def __init__(self, lookback_bars: int = 200, min_bars_forward: int = 30):
        if (
            not isinstance(lookback_bars,int) or isinstance(lookback_bars,bool)
            or lookback_bars < 2
            or not isinstance(min_bars_forward,int)
            or isinstance(min_bars_forward,bool) or min_bars_forward < 1
        ):
            raise ValueError("Backtester bar counts must be positive integers")
        self.lookback    = lookback_bars
        self.fwd         = min_bars_forward    # bars to simulate after signal
        self.trades:     list[BacktestTrade] = []
        self._trade_id   = 0

    def run(self, df: pd.DataFrame, tf: str,
            min_confidence: float = 68.0) -> list[BacktestTrade]:
        """
        Walk forward through df, scanning for signals, then simulating outcomes.
        """
        if not isinstance(tf, str) or tf not in TIMEFRAME_MINUTES:
            raise ValueError(f"Unsupported timeframe: {tf}")
        min_confidence = _legacy_control(min_confidence, "min_confidence")
        if not 0 <= min_confidence <= 100:
            raise ValueError("min_confidence must be finite and between 0 and 100")
        normalized=normalize_ohlc(df)
        assert_usable(inspect_quality(normalized,tf))
        df=normalized
        self.trades = []
        self._trade_id = 0
        n = len(df)
        required = self.lookback + self.fwd + 1
        if n < required:
            print(f"[Backtest] Not enough data: {n} bars (need {required})")
            return []

        print(f"[Backtest] Running on {tf}: {n} bars, scanning from bar {self.lookback}...")

        seen_signals = set()  # prevent duplicate signals

        from signal_lifecycle import filter_confirmed_entries

        # Evaluate every decision bar. Skipping four out of five bars changes
        # the strategy and misses short-lived confirmations.
        for i in range(self.lookback, n - self.fwd):
            sub_df = df.iloc[:i].copy()
            try:
                patterns, _ = filter_confirmed_entries(scan_all(sub_df, tf))
            except Exception as exc:
                raise RuntimeError(
                    f"Detector failed at {df.index[i-1]!s}; backtest aborted"
                ) from exc

            for p in patterns:
                try:
                    confidence=float(p.confidence)
                    stop=float(p.stop_loss)
                    target=float(p.take_profit)
                except (AttributeError,TypeError,ValueError):
                    continue
                if not math.isfinite(confidence) or not 0 <= confidence <= 100:
                    continue
                if confidence < min_confidence: continue
                if p.direction == Direction.NEUTRAL: continue

                # Deduplicate only the exact event. A global name/nearby-price
                # key suppresses valid later occurrences for the entire test.
                sig_key = (
                    f"{p.name}|{p.direction.value}|"
                    f"{getattr(p, 'timestamp', df.index[i-1])}"
                )
                if sig_key in seen_signals: continue

                # Enter at the next bar open, preserving the signal's technical
                # stop/target. Reject stale gap geometry instead of pretending
                # the signal close was fillable.
                next_open = float(df["Open"].iloc[i])
                if not all(math.isfinite(value) and value > 0
                           for value in (next_open,stop,target)):
                    continue
                valid = (
                    stop < next_open < target
                    if p.signal == "BUY"
                    else target < next_open < stop
                )
                if not valid:
                    continue
                live_risk = abs(next_open - stop)
                live_reward = abs(target - next_open)
                if live_risk <= 0:
                    continue
                seen_signals.add(sig_key)

                self._trade_id += 1
                trade = BacktestTrade(
                    id=self._trade_id,
                    strategy=p.name,
                    ptype=p.ptype.value,
                    direction=p.signal,
                    timeframe=tf,
                    entry=next_open,
                    stop_loss=stop,
                    take_profit=target,
                    rr=round(live_reward / live_risk, 4),
                    confidence=confidence,
                    bar_index=i,
                    timestamp=df.index[i-1].strftime("%Y-%m-%d %H:%M") if hasattr(df.index[i-1], 'strftime') else str(df.index[i-1]),
                )

                # Simulate outcome using forward bars
                self._simulate(trade, df, i)
                self.trades.append(trade)

        return self.trades

    def _simulate(self, trade: BacktestTrade, df: pd.DataFrame, start_bar: int):
        """Check forward bars to see if SL or TP was hit first."""
        H = df["High"].values
        L = df["Low"].values
        O = df["Open"].values
        C = df["Close"].values
        n = len(df)
        end_bar = min(start_bar + self.fwd, n)

        entry = trade.entry
        sl    = trade.stop_loss
        tp    = trade.take_profit
        risk  = abs(entry - sl)

        max_adv = 0.0
        max_mae = 0.0

        for b in range(start_bar, end_bar):
            op = O[b]; hi = H[b]; lo = L[b]
            mult = 1 if trade.direction == "BUY" else -1

            # Max favorable / adverse excursion
            if trade.direction == "BUY":
                favorable = hi - entry
                adverse   = entry - lo
            else:
                favorable = entry - lo
                adverse   = hi - entry

            max_adv = max(max_adv, favorable)
            max_mae = max(max_mae, adverse)

            # Check hit
            if trade.direction == "BUY":
                if b > start_bar and op <= sl:
                    trade.outcome     = "loss"
                    trade.exit_price  = op
                    trade.exit_bar    = b
                    trade.pnl_r       = round((op-entry)/risk, 4)
                    trade.bars_held   = b - start_bar
                    break
                if lo <= sl:
                    trade.outcome     = "loss"
                    trade.exit_price  = sl
                    trade.exit_bar    = b
                    trade.pnl_r       = -1.0
                    trade.bars_held   = b - start_bar
                    break
                if hi >= tp:
                    trade.outcome     = "win"
                    trade.exit_price  = tp
                    trade.exit_bar    = b
                    trade.pnl_r       = round(abs(tp - entry) / risk, 2) if risk > 0 else 0
                    trade.bars_held   = b - start_bar
                    break
            else:  # SELL
                if b > start_bar and op >= sl:
                    trade.outcome     = "loss"
                    trade.exit_price  = op
                    trade.exit_bar    = b
                    trade.pnl_r       = round((entry-op)/risk, 4)
                    trade.bars_held   = b - start_bar
                    break
                if hi >= sl:
                    trade.outcome     = "loss"
                    trade.exit_price  = sl
                    trade.exit_bar    = b
                    trade.pnl_r       = -1.0
                    trade.bars_held   = b - start_bar
                    break
                if lo <= tp:
                    trade.outcome     = "win"
                    trade.exit_price  = tp
                    trade.exit_bar    = b
                    trade.pnl_r       = round(abs(entry - tp) / risk, 2) if risk > 0 else 0
                    trade.bars_held   = b - start_bar
                    break
        else:
            # Neither hit — expired
            trade.outcome    = "expired"
            trade.exit_price = C[end_bar - 1] if end_bar > start_bar else entry
            trade.exit_bar   = end_bar
            trade.bars_held  = end_bar - start_bar
            if risk > 0:
                mult = 1 if trade.direction == "BUY" else -1
                trade.pnl_r = round((trade.exit_price - entry) * mult / risk, 2)

        trade.max_favorable = round(max_adv, 2)
        trade.max_adverse   = round(max_mae, 2)


# ─────────────────────────────────────────────────────────────
#  Results analyzer
# ─────────────────────────────────────────────────────────────

def analyze_results(trades: list[BacktestTrade]) -> dict:
    """Compute full statistics from backtest trades."""
    if not trades:
        return {}
    for trade in trades:
        if trade.outcome not in {"win","loss","expired"}:
            raise ValueError("Backtest contains an unresolved or invalid outcome")
        if trade.direction not in {"BUY","SELL"}:
            raise ValueError("Backtest contains an invalid direction")
        numeric = (
            trade.entry,trade.stop_loss,trade.take_profit,trade.rr,
            trade.confidence,trade.pnl_r,trade.exit_price,
            trade.max_adverse,trade.max_favorable,
        )
        try:
            finite=all(math.isfinite(float(value)) for value in numeric)
        except (TypeError,ValueError):
            finite=False
        if not finite:
            raise ValueError("Backtest contains non-finite numeric results")
        if (
            trade.outcome=="win" and trade.pnl_r <= 0
            or trade.outcome=="loss" and trade.pnl_r >= 0
        ):
            raise ValueError("Backtest outcome and R sign are inconsistent")

    total  = len(trades)
    wins   = [t for t in trades if t.outcome == "win"]
    losses = [t for t in trades if t.outcome == "loss"]
    expired = [t for t in trades if t.outcome == "expired"]
    decided = wins + losses

    # Expired observations are disclosed but are not wins or losses. Mixing
    # them into edge statistics dilutes win rate and expectancy.
    decided_total = len(decided)
    win_rate  = len(wins) / decided_total * 100 if decided_total else 0
    loss_rate = len(losses) / decided_total * 100 if decided_total else 0

    total_r   = sum(t.pnl_r for t in decided)
    avg_win_r = sum(t.pnl_r for t in wins)   / max(len(wins),  1)
    avg_los_r = sum(t.pnl_r for t in losses) / max(len(losses), 1)
    gross_loss = abs(sum(t.pnl_r for t in losses))
    profit_factor = (
        abs(sum(t.pnl_r for t in wins)) / gross_loss
        if gross_loss > 0 else None
    )

    # Expectancy = (WR * avg_win) + (LR * avg_loss)
    expectancy = (win_rate/100 * avg_win_r) + (loss_rate/100 * avg_los_r)

    # Max drawdown
    equity = 0.0; peak = 0.0; max_dd = 0.0
    for t in sorted(decided, key=lambda item: item.bar_index):
        equity += t.pnl_r
        peak    = max(peak, equity)
        dd      = peak - equity
        max_dd  = max(max_dd, dd)

    # Per-strategy breakdown
    strategies = {}
    for t in decided:
        # Simplify strategy name
        sname = _simplify_name(t.strategy)
        if sname not in strategies:
            strategies[sname] = {"total":0,"wins":0,"losses":0,"total_r":0,"signals":[]}
        strategies[sname]["total"]   += 1
        strategies[sname]["total_r"] += t.pnl_r
        if t.outcome == "win":  strategies[sname]["wins"]   += 1
        if t.outcome == "loss": strategies[sname]["losses"] += 1
        strategies[sname]["signals"].append(t.direction)

    strat_stats = {}
    for sname, s in strategies.items():
        wr = s["wins"] / s["total"] * 100 if s["total"] > 0 else 0
        strat_stats[sname] = {
            "total":   s["total"],
            "wins":    s["wins"],
            "losses":  s["losses"],
            "win_rate": round(wr, 1),
            "total_r": round(s["total_r"], 2),
            "avg_r":   round(s["total_r"] / s["total"], 2) if s["total"] > 0 else 0,
        }
    strat_stats = dict(sorted(strat_stats.items(), key=lambda x: x[1]["win_rate"], reverse=True))

    # Per-type breakdown
    types = {}
    for t in decided:
        if t.ptype not in types:
            types[t.ptype] = {"total":0,"wins":0,"total_r":0}
        types[t.ptype]["total"] += 1
        types[t.ptype]["total_r"] += t.pnl_r
        if t.outcome == "win": types[t.ptype]["wins"] += 1

    type_stats = {k: {"total":v["total"],"win_rate":round(v["wins"]/v["total"]*100,1),"total_r":round(v["total_r"],2)} for k,v in types.items()}

    # Equity curve (cumulative R)
    cum_r = 0.0; equity_curve = []
    for t in sorted(decided, key=lambda item: item.bar_index):
        cum_r += t.pnl_r
        equity_curve.append({"bar": t.bar_index, "cum_r": round(cum_r, 3), "outcome": t.outcome})

    return {
        "generated":    datetime.now().strftime("%Y-%m-%d %H:%M"),
        "total_trades": decided_total,
        "total_records": total,
        "wins":         len(wins),
        "losses":       len(losses),
        "expired":      len(expired),
        "win_rate":     round(win_rate, 1),
        "total_r":      round(total_r, 2),
        "avg_win_r":    round(avg_win_r, 2),
        "avg_loss_r":   round(avg_los_r, 2),
        "profit_factor": (
            round(profit_factor, 2) if profit_factor is not None else None
        ),
        "expectancy":   round(expectancy, 3),
        "max_drawdown_r": round(max_dd, 2),
        "by_strategy":  strat_stats,
        "by_type":      type_stats,
        "equity_curve": equity_curve[-200:],  # last 200 points
        "trades":       [t.to_dict() for t in trades[-100:]],  # includes expirations
    }

def _simplify_name(name: str) -> str:
    for k in ["Resistance-Flip","Support-Flip"]:
        if k in name: return "S/R Flip Retest"
    if "Consolidation Breakout" in name: return "Consolidation Breakout"
    if "EMA Trend Pullback"     in name: return "EMA Trend Continuation"
    if "Stop-Hunt Reversal"     in name: return "Stop-Hunt Reversal"
    if "CHoCH"  in name: return "CHoCH"
    if "OTE"    in name: return "ICT OTE"
    if "Order Block" in name: return "Order Block"
    if "Alligator"   in name: return "Alligator"
    if "EMA "        in name: return "EMA Signal"
    if "RSI"         in name: return "RSI Signal"
    if "MACD"        in name: return "MACD Signal"
    if "OBV"         in name: return "OBV Signal"
    if "Volume Spike" in name: return "Volume Spike"
    return name[:30]


# ─────────────────────────────────────────────────────────────
#  Monte Carlo equity simulation
# ─────────────────────────────────────────────────────────────

def monte_carlo(win_rate: float, avg_win_r: float, avg_loss_r: float,
                n_trades: int = 100, n_simulations: int = 1000,
                initial_balance: float = 10000, risk_pct: float = 1.0,
                *, seed: int = 23) -> dict:
    """Legacy independent binary model from supplied means, not a forecast.

    This cannot recover observed R dispersion, breakeven outcomes or streaks.
    The main runner intentionally uses block_bootstrap_equity instead.
    """
    import random
    from event_backtester import _equity_risk_fraction, _compound_equity
    if (
        not isinstance(n_trades, int) or isinstance(n_trades, bool) or n_trades < 1
        or not isinstance(n_simulations, int) or isinstance(n_simulations, bool) or n_simulations < 1
        or not isinstance(seed, int) or isinstance(seed, bool) or not finite_number(seed)
        or not all(finite_number(x) for x in (win_rate, avg_win_r, avg_loss_r, initial_balance, risk_pct))
        or not 0 <= win_rate <= 100 or initial_balance <= 0 or not 0 < risk_pct <= 100
        or avg_win_r < 0 or avg_loss_r > 0
        or (win_rate > 0 and avg_win_r <= 0)
        or (win_rate < 100 and avg_loss_r >= 0)
    ):
        raise ValueError("Invalid legacy Monte Carlo configuration")
    initial_balance, risk_pct = (finite_float(x, "Legacy Monte Carlo configuration control") for x in (initial_balance, risk_pct))
    win_rate, avg_win_r, avg_loss_r = (finite_float(x, "Legacy Monte Carlo configuration control") for x in (win_rate, avg_win_r, avg_loss_r))
    risk_fraction = _equity_risk_fraction(initial_balance, risk_pct)
    rng = random.Random(seed)
    results = []
    for _ in range(n_simulations):
        balance = initial_balance
        equity_curve = [balance]
        for _ in range(n_trades):
            result_r = avg_win_r if rng.random() < win_rate / 100 else avg_loss_r
            balance = _compound_equity(balance, risk_fraction, result_r)
            equity_curve.append(balance)
        results.append(equity_curve)

    final_balances = [row[-1] for row in results]
    percentiles = [float(np.percentile(final_balances, q)) for q in (5, 25, 50, 75, 95)]
    if not all(math.isfinite(value) for value in percentiles):
        raise ValueError("Legacy Monte Carlo percentile is non-finite")
    prob_profit = round(sum(value > initial_balance for value in final_balances) / n_simulations * 100, 1)
    terminal_half_loss = round(sum(value / initial_balance < 0.5 for value in final_balances) / n_simulations * 100, 1)
    sample_indices = [round(index * (n_simulations - 1) / 9) for index in range(10)]
    return {
        "method": "legacy independent Bernoulli model from supplied mean win/loss R",
        "model_limits": "not an observed-return bootstrap; ignores breakeven, within-outcome dispersion and serial dependence; not a forecast",
        "seed": seed,
        "n_simulations": n_simulations,
        "n_trades": n_trades,
        "initial_balance": initial_balance,
        "risk_pct": risk_pct,
        "p5": round(percentiles[0], 2),
        "p25": round(percentiles[1], 2),
        "p50": round(percentiles[2], 2),
        "p75": round(percentiles[3], 2),
        "p95": round(percentiles[4], 2),
        "prob_profit": prob_profit,
        "prob_terminal_half_loss": terminal_half_loss,
        "prob_ruin": terminal_half_loss,
        "prob_ruin_semantics": "legacy alias: terminal balance <50% of initial, not bankruptcy or an intrapath barrier",
        "sample_curves": [[round(value, 2) for value in results[index][:51]] for index in sample_indices],
    }


# ─────────────────────────────────────────────────────────────
#  Main runner
# ─────────────────────────────────────────────────────────────

def data_fingerprint(df_map) -> str:
    """SHA-256 over the canonical bar data a backtest actually consumed.

    Round 77: result files carried coverage metadata (which timeframes,
    how many bars, first/last timestamps) but nothing tying them to the
    DATA — the same coverage block fits different bars. The fingerprint
    hashes each timeframe's index and OHLC columns so a result file can
    be matched to the exact series it was computed from.
    """
    import hashlib

    digest = hashlib.sha256()
    for tf in sorted(df_map or {}):
        df = df_map[tf]
        if df is None:
            continue
        digest.update(f"{tf}:{len(df)}:".encode())
        digest.update(pd.util.hash_pandas_object(df.index, index=False).values.tobytes())
        for column in ("open", "high", "low", "close"):
            if column in df.columns:
                digest.update(pd.util.hash_pandas_object(df[column], index=False).values.tobytes())
    return digest.hexdigest()


def run_backtest(timeframes=None, bars=500, min_confidence=68.0,
                 initial_balance=10000, risk_pct=1.0):
    """Run full backtest and save results."""
    requested = ("M5", "M15", "H1") if timeframes is None else timeframes
    if not isinstance(requested, (list, tuple)):
        raise ValueError("timeframes must be a unique non-empty list of supported names")
    tfs = tuple(requested)  # Validate and execute the same immutable snapshot.
    if (
        not tfs
        or any(not isinstance(tf,str) or tf not in TIMEFRAME_MINUTES for tf in tfs)
        or len(set(tfs)) != len(tfs)
    ):
        raise ValueError("timeframes must be a unique non-empty list of supported names")
    if (
        not isinstance(bars,int) or isinstance(bars,bool) or bars < 181
    ):
        raise ValueError("bars must be an integer of at least 181")
    numeric = tuple(_legacy_control(value, label) for value, label in (
        (min_confidence, "backtest confidence"),
        (initial_balance, "backtest balance"), (risk_pct, "backtest risk"),
    ))
    min_confidence,initial_balance,risk_pct=numeric
    if (
        not all(math.isfinite(value) for value in numeric)
        or not 0 <= min_confidence <= 100
        or initial_balance <= 0
        or not 0 < risk_pct <= 10
    ):
        raise ValueError("backtest confidence, balance, or risk is out of range")
    from event_backtester import _equity_risk_fraction
    _equity_risk_fraction(initial_balance, risk_pct)
    if not MT5_AVAILABLE:
        print("[Backtest] ERROR: MetaTrader5 not available.")
        return None

    feed = MT5Feed("BTCUSD")
    if not feed.connect():
        print("[Backtest] ERROR: Cannot connect to MT5.")
        return None

    all_trades = []
    regime_data = {}
    frames = {}

    print(f"\n{'='*56}")
    print("  BTCUSD Backtest Engine")
    print(f"  Timeframes : {tfs}")
    print(f"  History    : {bars} bars per TF")
    print(f"  Min Conf   : {min_confidence}%")
    print(f"{'='*56}\n")

    try:
        for tf in tfs:
            print(f"[{tf}] Loading {bars} bars...")
            df = feed.get_ohlcv(tf, bars=bars)
            if df is None or len(df) < 150:
                print(f"[{tf}] Insufficient data, skipping.")
                continue
            frames[tf] = df

            # Detect current market regime
            regime_data[tf] = detect_regime(df)
            print(f"[{tf}] Regime: {regime_data[tf]['regime']} (ADX={regime_data[tf]['adx']})")

            # Run backtest
            bt = Backtester(lookback_bars=150, min_bars_forward=30)
            trades = bt.run(df, tf, min_confidence=min_confidence)
            all_trades.extend(trades)
            print(f"[{tf}] → {len(trades)} trades simulated")
    finally:
        feed.disconnect()

    if not all_trades:
        print("\n[Backtest] No trades found. Try lowering min_confidence.")
        return None

    # Analyze
    print(f"\n[Backtest] Analyzing {len(all_trades)} total trades...")
    results = analyze_results(all_trades)
    results["regime"] = {tf: {k: v for k, v in r.items() if k != "best_strategies" and k != "avoid_strategies"} for tf, r in regime_data.items()}
    results["regime_recommendations"] = {tf: {"best": r["best_strategies"], "avoid": r["avoid_strategies"], "confidence_adj": r["confidence_adj"]} for tf, r in regime_data.items()}

    # Preserve observed local streaks rather than generating independent
    # Bernoulli wins/losses from aggregate averages.
    from event_backtester import block_bootstrap_equity
    mc = block_bootstrap_equity(
        all_trades, n_trades=100, n_simulations=500,
        initial_balance=initial_balance, risk_pct=risk_pct, seed=23,
    )
    if mc is not None:
        results["monte_carlo"] = mc

    # Round 77: the legacy writer shares RESULTS_FILE with the server's
    # event backtester but stamped no engine block at all, so its files
    # were indistinguishable from the main engine's. Stamp provenance.
    results["engine"] = {"name": "legacy",
                         "data_fingerprint": data_fingerprint(frames)}

    # Save
    atomic_json_write(RESULTS_FILE,results)
    try:
        # Round 93: same bounded run history the server records.
        from backtest_history import HISTORY_FILENAME, record_run
        record_run(pathlib.Path(__file__).parent / HISTORY_FILENAME, results)
    except Exception:
        pass  # history is visibility; never fail a completed run
    print(f"\n[Backtest] Results saved → {RESULTS_FILE}")

    # Print summary
    print(f"\n{'='*56}")
    print("  BACKTEST RESULTS SUMMARY")
    print(f"{'='*56}")
    print(f"  Total trades  : {results['total_trades']}")
    print(f"  Win rate      : {results['win_rate']}%")
    print(f"  Total R       : {results['total_r']:+.2f}R")
    print(f"  Avg win       : {results['avg_win_r']:+.2f}R")
    print(f"  Avg loss      : {results['avg_loss_r']:+.2f}R")
    print(f"  Profit factor : {results['profit_factor']}")
    print(f"  Expectancy    : {results['expectancy']:+.3f}R per trade")
    print(f"  Max drawdown  : {results['max_drawdown_r']:.2f}R")
    print("\n  Top strategies by win rate:")
    for sname, s in list(results["by_strategy"].items())[:5]:
        print(f"    {sname:<30} {s['win_rate']}% WR  {s['total_r']:+.1f}R  ({s['total']} trades)")

    if "monte_carlo" in results:
        mc = results["monte_carlo"]
        print(f"\n  Monte Carlo ({mc['n_simulations']} simulations, {mc['n_trades']} trades, {mc['risk_pct']}% risk):")
        print(f"    Best case (95th)  : ${mc['p95']:,.0f}")
        print(f"    Likely (50th)     : ${mc['p50']:,.0f}")
        print(f"    Worst case (5th)  : ${mc['p5']:,.0f}")
        print(f"    Probability profit: {mc['prob_profit']}%")

    return results


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="BTCUSD Backtest Engine")
    p.add_argument("--tfs",      default="M5,M15,H1")
    p.add_argument("--bars",     default=500, type=int)
    p.add_argument("--minconf",  default=68,  type=float)
    p.add_argument("--balance",  default=10000, type=float)
    p.add_argument("--risk",     default=1.0,   type=float)
    args = p.parse_args()

    run_backtest(
        timeframes=args.tfs.split(","),
        bars=args.bars,
        min_confidence=args.minconf,
        initial_balance=args.balance,
        risk_pct=args.risk
    )
