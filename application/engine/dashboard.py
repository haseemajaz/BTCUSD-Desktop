"""
dashboard.py — Real-time terminal dashboard.
Renders a live updating screen with price, signals, and guidance.
Uses only built-in Python (no curses dependency issues on Windows).
"""

import os
import sys
import time
from datetime import datetime
from collections import deque
from patterns import Pattern, Direction, PatternType


# ── ANSI codes ───────────────────────────────────────────────
R     = "\033[0m"
BOLD  = "\033[1m"
DIM   = "\033[2m"
GREEN = "\033[92m"
RED   = "\033[91m"
YEL   = "\033[93m"
CYAN  = "\033[96m"
BLUE  = "\033[94m"
MAG   = "\033[95m"
WHITE = "\033[97m"
BG_G  = "\033[42m"
BG_R  = "\033[41m"
BG_Y  = "\033[43m"

def clr():
    os.system("cls" if os.name == "nt" else "clear")

def pad(s: str, width: int, align: str = "left") -> str:
    visible = s.replace(BOLD,"").replace(R,"").replace(DIM,"")
    visible = "".join(c for c in visible if c.isprintable() or c == " ")
    # Strip remaining ANSI
    import re
    visible = re.sub(r'\033\[[0-9;]*m', '', visible)
    extra   = max(0, width - len(visible))
    if align == "right":
        return " " * extra + s
    elif align == "center":
        lp = extra // 2
        return " " * lp + s + " " * (extra - lp)
    return s + " " * extra

W = 72  # dashboard width

def line(char="─"):
    return f"{DIM}{char * W}{R}"

def header_line(text):
    return f"{CYAN}{BOLD}{'─'*3} {text} {'─'*(W-5-len(text))}{R}"

def sig_color(p: Pattern) -> str:
    if p.direction == Direction.BULLISH: return GREEN
    if p.direction == Direction.BEARISH: return RED
    return YEL

def conf_bar(conf: float, width: int = 20) -> str:
    filled = int(conf / 100 * width)
    empty  = width - filled
    if conf >= 80:   clr_b = GREEN
    elif conf >= 70: clr_b = YEL
    else:            clr_b = RED
    return f"{clr_b}{'█'*filled}{DIM}{'░'*empty}{R}"


class TerminalDashboard:
    def __init__(self, max_history: int = 50):
        self.signal_history: deque[Pattern] = deque(maxlen=max_history)
        self.scan_count   = 0
        self.start_time   = time.time()
        self.last_price   = 0.0
        self.last_spread  = 0.0
        self.account      = {}
        self.timeframes   = []
        self.pattern_counts: dict[str, int] = {}

    def add_signals(self, patterns: list[Pattern]):
        for p in patterns:
            self.signal_history.appendleft(p)

    def render(self, tick: dict, scan_results: dict[str, list[Pattern]], ctx_map: dict = None):
        self.scan_count += 1
        cur   = tick.get("mid",    self.last_price)
        prev  = self.last_price
        spread = tick.get("spread", 0)
        self.last_price  = cur
        self.last_spread = spread

        chg   = cur - prev if prev else 0
        chg_p = chg / prev * 100 if prev else 0
        arrow = "▲" if chg >= 0 else "▼"
        p_clr = GREEN if chg >= 0 else RED

        uptime_s = int(time.time() - self.start_time)
        h, m, s  = uptime_s//3600, (uptime_s%3600)//60, uptime_s%60

        all_patterns = []
        for tf_patterns in scan_results.values():
            all_patterns += tf_patterns

        buy_count  = sum(1 for p in all_patterns if p.direction == Direction.BULLISH)
        sell_count = sum(1 for p in all_patterns if p.direction == Direction.BEARISH)
        total      = len(all_patterns)
        bias       = "BULL" if buy_count > sell_count else "BEAR" if sell_count > buy_count else "NEUT"
        bias_c     = GREEN if bias=="BULL" else RED if bias=="BEAR" else YEL

        clr()

        # ── Title ──
        title = "  BTCUSD PATTERN SCANNER  v3.4  —  LIVE  "
        print(f"{CYAN}{BOLD}{'━'*W}{R}")
        print(f"{CYAN}{BOLD}{title.center(W)}{R}")
        print(f"{CYAN}{BOLD}{'━'*W}{R}")

        # ── Price row ──
        price_str = f"{BOLD}{WHITE}${cur:,.2f}{R}"
        chg_str   = f"{p_clr}{BOLD}{arrow} {chg:+.2f} ({chg_p:+.2f}%){R}"
        spread_str = f"{DIM}Spread: {spread:.2f}{R}"
        time_str  = f"{DIM}{datetime.now().strftime('%H:%M:%S')}{R}"
        print(f"  {price_str}  {chg_str}   {spread_str}   {time_str}")

        # ── Account strip (if available) ──
        if self.account:
            acc = self.account
            eq  = acc.get("equity", 0)
            pl  = acc.get("profit", 0)
            pl_c = GREEN if pl >= 0 else RED
            print(f"  {DIM}Eq: ${eq:,.2f}  |  P&L: {pl_c}${pl:+.2f}{R}{DIM}  |  Free: ${acc.get('free_margin',0):,.2f}  |  {acc.get('server','')}{R}")

        print(line())

        # ── Multi-TF Bias + 20-bar Context Grade ──
        print(f"  {BOLD}Signal Bias{R}  {bias_c}{BOLD}{bias}{R}   "
              f"{GREEN}{buy_count}▲BUY{R}  {RED}{sell_count}▼SELL{R}   "
              f"{DIM}Total patterns: {total}{R}   "
              f"{DIM}Uptime: {h:02d}:{m:02d}:{s:02d}  Scans: {self.scan_count}{R}")

        # Per-TF summary bar with context grade
        for tf, patterns in scan_results.items():
            bs = sum(1 for p in patterns if p.direction==Direction.BULLISH)
            be = sum(1 for p in patterns if p.direction==Direction.BEARISH)
            bar_b = f"{GREEN}{'█'*min(bs,8)}{R}" if bs else ""
            bar_r = f"{RED}{'█'*min(be,8)}{R}"   if be else ""
            top_p = patterns[0] if patterns else None
            top_s = f"{sig_color(top_p)}{top_p.name[:20]}{R}" if top_p else f"{DIM}scanning...{R}"

            # Context grade badge
            ctx = ctx_map.get(tf) if ctx_map else None
            if ctx:
                grade_c = GREEN if ctx.grade=="A" else YEL if ctx.grade=="B" else DIM
                trend_c = GREEN if ctx.trend_dir=="UP" else RED if ctx.trend_dir=="DOWN" else YEL
                grade_s = f"{grade_c}{BOLD}[{ctx.grade}]{R} {trend_c}{ctx.trend_dir}{R} {DIM}{ctx.momentum[:10]}{R}"
                rsi_c   = GREEN if ctx.rsi < 40 else RED if ctx.rsi > 60 else DIM
                rsi_s   = f"{rsi_c}RSI{ctx.rsi:.0f}{R}"
                print(f"  {CYAN}{tf:<4}{R}  {grade_s}  {rsi_s}  {bar_b}{bar_r}  {DIM}{len(patterns):>2}sig{R}  {top_s}")
            else:
                print(f"  {CYAN}{tf:<4}{R}  {bar_b}{bar_r}  {DIM}{len(patterns):>2} patterns{R}  →  {top_s}")

        print(line())

        # ── 20-Bar Context Detail (best TF) ──
        if ctx_map:
            best_ctx_tf = None; best_grade = "C"
            for tf, ctx in ctx_map.items():
                if ctx.grade == "A": best_ctx_tf = tf; best_grade = "A"; break
                if ctx.grade == "B" and best_grade != "A": best_ctx_tf = tf; best_grade = "B"
            if best_ctx_tf and ctx_map[best_ctx_tf]:
                bctx = ctx_map[best_ctx_tf]
                gc = GREEN if bctx.grade=="A" else YEL
                print(header_line(f"20-BAR DEEP READ  [{best_ctx_tf}  Grade {bctx.grade}]"))
                print(f"  {gc}{BOLD}{bctx.trend_dir} | {bctx.structure} | Momentum: {bctx.momentum}{R}")
                print(f"  {DIM}Candle bias: {bctx.candle_bias:+.2f}  Wick: {bctx.wick_pressure}  Vol: {bctx.volume_trend}  EMA: {bctx.ema_alignment}{R}")
                print(f"  {DIM}Range: ${bctx.recent_low:,.2f}–${bctx.recent_high:,.2f}  ATR: {bctx.atr:.1f}  Volatility: {bctx.volatility}{R}")
                print(f"  {DIM}{bctx.sr_proximity}{R}")
                ea_c = GREEN if "BUY" in bctx.entry_advice or "LONG" in bctx.entry_advice else RED if "SELL" in bctx.entry_advice or "SHORT" in bctx.entry_advice else YEL
                print(f"  {ea_c}{bctx.entry_advice[:W-4]}{R}")
                print(f"  {YEL}{bctx.risk_note}{R}")
                print(line())

        # ── Top signals ──
        print(header_line("TOP SIGNALS  (context-adjusted confidence)"))
        top_all = sorted(all_patterns, key=lambda p: p.confidence, reverse=True)
        shown   = 0
        seen_n  = set()
        for p in top_all:
            if p.name in seen_n:
                continue
            seen_n.add(p.name)
            sc = sig_color(p)
            sig_label = f"{sc}{BOLD}{p.signal:<4}{R}"
            tf_label  = f"{CYAN}{p.timeframe:<4}{R}"
            name_f    = f"{sc}{p.name[:26]:<26}{R}"
            conf_f    = conf_bar(p.confidence, 12)
            rr_f      = f"{DIM}1:{p.rr}{R}"
            print(f"  {sig_label} {tf_label}  {name_f}  {conf_f} {p.confidence:.0f}%  {rr_f}")
            # Show notes stripped of the context header for readability
            raw_notes = p.notes.split("|| ")[-1] if "|| " in p.notes else p.notes
            print(f"       {DIM}E:${p.entry:,.2f}  SL:${p.stop_loss:,.2f}  TP:${p.take_profit:,.2f}   {raw_notes[:44]}{R}")
            shown += 1
            if shown >= 8:
                break
        if shown == 0:
            print(f"  {DIM}Scanning... waiting for patterns.{R}")

        print(line())

        # ── Trade guidance ──
        print(header_line("TRADE GUIDANCE"))
        bull_top = [p for p in top_all if p.direction==Direction.BULLISH][:3]
        bear_top = [p for p in top_all if p.direction==Direction.BEARISH][:3]

        if bull_top and bear_top:
            bc = bull_top[0].confidence
            rc = bear_top[0].confidence
            if bc > rc + 10:
                guidance  = f"{GREEN}{BOLD}LEAN LONG{R}"
                reasoning = f"{GREEN}Buy signals stronger (top conf {bc:.0f}% vs {rc:.0f}%){R}"
            elif rc > bc + 10:
                guidance  = f"{RED}{BOLD}LEAN SHORT{R}"
                reasoning = f"{RED}Sell signals stronger (top conf {rc:.0f}% vs {bc:.0f}%){R}"
            else:
                guidance  = f"{YEL}{BOLD}MIXED — WAIT{R}"
                reasoning = f"{YEL}Buy/Sell signals balanced. No clear edge. Wait.{R}"
        elif bull_top:
            guidance  = f"{GREEN}{BOLD}LEAN LONG{R}"
            reasoning = f"{GREEN}Only buy signals detected.{R}"
        elif bear_top:
            guidance  = f"{RED}{BOLD}LEAN SHORT{R}"
        self.scan_count += 1
        cur   = tick.get("mid",    self.last_price)
        prev  = self.last_price
        spread = tick.get("spread", 0)
        self.last_price  = cur
        self.last_spread = spread

        chg   = cur - prev if prev else 0
        chg_p = chg / prev * 100 if prev else 0
        arrow = "▲" if chg >= 0 else "▼"
        p_clr = GREEN if chg >= 0 else RED

        uptime_s = int(time.time() - self.start_time)
        h, m, s  = uptime_s//3600, (uptime_s%3600)//60, uptime_s%60

        all_patterns = []
        for tf_patterns in scan_results.values():
            all_patterns += tf_patterns

        # Count by type
        buy_count  = sum(1 for p in all_patterns if p.direction == Direction.BULLISH)
        sell_count = sum(1 for p in all_patterns if p.direction == Direction.BEARISH)
        total      = len(all_patterns)
        bias       = "BULL" if buy_count > sell_count else "BEAR" if sell_count > buy_count else "NEUT"
        bias_c     = GREEN if bias=="BULL" else RED if bias=="BEAR" else YEL

        clr()

        # ── Title ──
        title = "  BTCUSD PATTERN SCANNER  —  LIVE  "
        print(f"{CYAN}{BOLD}{'━'*W}{R}")
        print(f"{CYAN}{BOLD}{title.center(W)}{R}")
        print(f"{CYAN}{BOLD}{'━'*W}{R}")

        # ── Price row ──
        price_str = f"{BOLD}{WHITE}${cur:,.2f}{R}"
        chg_str   = f"{p_clr}{BOLD}{arrow} {chg:+.2f} ({chg_p:+.2f}%){R}"
        spread_str = f"{DIM}Spread: {spread:.2f}{R}"
        time_str  = f"{DIM}{datetime.now().strftime('%H:%M:%S')}{R}"
        print(f"  {price_str}  {chg_str}   {spread_str}   {time_str}")

        # ── Account strip (if available) ──
        if self.account:
            acc = self.account
            eq  = acc.get("equity", 0)
            pl  = acc.get("profit", 0)
            pl_c = GREEN if pl >= 0 else RED
            print(f"  {DIM}Eq: ${eq:,.2f}  |  P&L: {pl_c}${pl:+.2f}{R}{DIM}  |  Free: ${acc.get('free_margin',0):,.2f}  |  {acc.get('server','')}{R}")

        print(line())

        # ── Multi-TF Bias ──
        print(f"  {BOLD}Signal Bias{R}  {bias_c}{BOLD}{bias}{R}   "
              f"{GREEN}{buy_count}▲BUY{R}  {RED}{sell_count}▼SELL{R}   "
              f"{DIM}Total patterns: {total}{R}   "
              f"{DIM}Uptime: {h:02d}:{m:02d}:{s:02d}  Scans: {self.scan_count}{R}")

        # Per-TF summary bar
        for tf, patterns in scan_results.items():
            bs = sum(1 for p in patterns if p.direction==Direction.BULLISH)
            be = sum(1 for p in patterns if p.direction==Direction.BEARISH)
            bar_b = f"{GREEN}{'█'*bs}{R}" if bs else ""
            bar_r = f"{RED}{'█'*be}{R}" if be else ""
            top_p = patterns[0] if patterns else None
            top_s = f"{sig_color(top_p)}{top_p.name[:22]}{R}" if top_p else f"{DIM}no patterns{R}"
            print(f"  {CYAN}{tf:<4}{R}  {bar_b}{bar_r}  {DIM}{len(patterns):>2} patterns{R}  →  {top_s}")

        print(line())

        # ── Top signals ──
        print(header_line("TOP SIGNALS"))
        top_all = sorted(all_patterns, key=lambda p: p.confidence, reverse=True)
        shown   = 0
        seen_n  = set()
        for p in top_all:
            if p.name in seen_n:
                continue
            seen_n.add(p.name)
            sc = sig_color(p)
            sig_label = f"{sc}{BOLD}{p.signal:<4}{R}"
            tf_label  = f"{CYAN}{p.timeframe:<4}{R}"
            name_f    = f"{sc}{p.name:<28}{R}"
            conf_f    = conf_bar(p.confidence, 14)
            rr_f      = f"{DIM}1:{p.rr}{R}"
            print(f"  {sig_label} {tf_label}  {name_f}  {conf_f}  {rr_f}")
            print(f"       {DIM}E:${p.entry:,.2f}  SL:${p.stop_loss:,.2f}  TP:${p.take_profit:,.2f}   {p.notes[:42]}{R}")
            shown += 1
            if shown >= 8:
                break
        if shown == 0:
            print(f"  {DIM}Scanning... waiting for patterns.{R}")

        print(line())

        # ── Trade guidance ──
        print(header_line("TRADE GUIDANCE"))
        bull_top = [p for p in top_all if p.direction==Direction.BULLISH][:3]
        bear_top = [p for p in top_all if p.direction==Direction.BEARISH][:3]

        if bull_top and bear_top:
            bc = bull_top[0].confidence
            rc = bear_top[0].confidence
            if bc > rc + 10:
                guidance  = f"{GREEN}{BOLD}LEAN LONG{R}"
                reasoning = f"{GREEN}Buy signals stronger (top conf {bc:.0f}% vs {rc:.0f}%){R}"
            elif rc > bc + 10:
                guidance  = f"{RED}{BOLD}LEAN SHORT{R}"
                reasoning = f"{RED}Sell signals stronger (top conf {rc:.0f}% vs {bc:.0f}%){R}"
            else:
                guidance  = f"{YEL}{BOLD}MIXED — WAIT{R}"
                reasoning = f"{YEL}Buy/Sell signals balanced. No clear edge. Wait.{R}"
        elif bull_top:
            guidance  = f"{GREEN}{BOLD}LEAN LONG{R}"
            reasoning = f"{GREEN}Only buy signals detected.{R}"
        elif bear_top:
            guidance  = f"{RED}{BOLD}LEAN SHORT{R}"
            reasoning = f"{RED}Only sell signals detected.{R}"
        else:
            guidance  = f"{DIM}SCANNING...{R}"
            reasoning = f"{DIM}No clear pattern yet.{R}"

        print(f"  Direction : {guidance}")
        print(f"  Reason    : {reasoning}")

        # Best trade right now
        if top_all:
            best = top_all[0]
            bc   = sig_color(best)
            print(f"  Best Trade: {bc}{BOLD}{best.signal} {best.name} [{best.timeframe}]{R}")
            print(f"             Entry ${best.entry:,.2f}  |  SL ${best.stop_loss:,.2f}  |  TP ${best.take_profit:,.2f}  |  1:{best.rr} R:R")
            print(f"             {DIM}{best.notes}{R}")

        print(line())

        # ── Recent alert history ──
        print(header_line("RECENT ALERTS"))
        hist_shown = list(self.signal_history)[:5]
        if hist_shown:
            for p in hist_shown:
                sc  = sig_color(p)
                ts  = p.timestamp.strftime("%H:%M")
                print(f"  {DIM}{ts}{R}  {sc}{p.signal:<4}{R}  {CYAN}{p.timeframe:<4}{R}  {sc}{p.name:<28}{R}  {DIM}1:{p.rr}{R}")
        else:
            print(f"  {DIM}No alerts yet — scanner running...{R}")

        print(f"{CYAN}{'━'*W}{R}")
        print(f"  {DIM}Press Ctrl+C to stop  |  Signals logged to logs/{LOG_FILE_NAME}{R}")
        sys.stdout.flush()


def LOG_FILE_NAME():
    from datetime import datetime
    return f"signals_{datetime.now().strftime('%Y%m%d')}.log"
