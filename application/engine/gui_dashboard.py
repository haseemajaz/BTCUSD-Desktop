"""
gui_dashboard.py — Professional live GUI dashboard for BTCUSD Pattern Scanner.
Uses tkinter (built into Python — no extra install needed).
Runs in its own thread alongside the scanner loop.
"""

import tkinter as tk
from tkinter import ttk, messagebox
import threading
import copy
import logging
import time
from datetime import datetime, timezone
from collections import deque
from patterns import Pattern, Direction, PatternType
from analysis_export import export_latest_to_desktop
from live_safety import validate_live_quote, evidence_freshness
from runtime_utils import finite_number
from console_packets import validate_intelligence, validate_radar, validate_matrix
from desktop_eligibility import filter_display_signals

_LOG = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────
#  Color palette
# ─────────────────────────────────────────────────────────────
BG        = "#0d0f14"
BG2       = "#13161e"
BG3       = "#1a1d28"
BORDER    = "#252836"
GREEN     = "#00e676"
GREEN_DIM = "#004d2e"
RED       = "#ff4444"
RED_DIM   = "#4d0000"
BTC      = "#f5c842"
GOLD_DIM  = "#3d3000"
BLUE      = "#4db8ff"
PURPLE    = "#b388ff"
GREY      = "#5a6070"
WHITE     = "#e8ecf4"
WHITE2    = "#b0b8cc"
CYAN      = "#00bcd4"


def dir_color(d: Direction) -> str:
    if d == Direction.BULLISH: return GREEN
    if d == Direction.BEARISH: return RED
    return BTC


def conf_color(c: float) -> str:
    if c >= 80: return GREEN
    if c >= 70: return BTC
    return RED


def ptype_color(p: PatternType) -> str:
    return {
        PatternType.CHART:     BTC,
        PatternType.CANDLE:    BLUE,
        PatternType.SR:        PURPLE,
        PatternType.INDICATOR: CYAN,
        PatternType.VOLUME:    GREEN,
    }.get(p, WHITE2)


# ─────────────────────────────────────────────────────────────
#  Main GUI Window
# ─────────────────────────────────────────────────────────────

class GUIDashboard:
    def __init__(self):
        self.root        = None
        self.running     = False
        self._lock       = threading.Lock()
        self._tick       = {}
        self._scan_res   = {}
        self._ctx_map    = {}
        self._intelligence = {}
        self._radar       = {}
        self._candle_matrix = {}
        self._history    = deque(maxlen=100)
        self._scan_count = 0
        self._input_error = None
        self._account    = {}
        self._start_time = time.time()
        self._thread     = None

    # ── Public API (called from scanner thread) ──────────────

    def update(self, tick: dict, scan_results: dict, account: dict = None,
               ctx_map: dict = None, intelligence: dict = None,
               radar: dict = None, candle_matrix: dict = None):
        # Own all mutable inputs before publication. The same lock serializes
        # preparation and commit, so a slower update cannot overtake a newer one.
        with self._lock:
            try:
                packets = (tick, scan_results, *({} if value is None else value
                           for value in (account,ctx_map,intelligence,radar,candle_matrix)))
                if any(not isinstance(value, dict) for value in packets):
                    raise ValueError("Desktop update packets must be dictionaries")
                for timeframe, rows in scan_results.items():
                    if (not isinstance(timeframe, str) or not timeframe
                            or not isinstance(rows, (list, tuple))
                            or any(not isinstance(row, Pattern) for row in rows)):
                        raise ValueError("Desktop signals require timeframe pattern sequences")
                owned = copy.deepcopy(packets)
                all_p = [pattern for rows in owned[1].values() for pattern in rows]
                best = sorted(all_p, key=lambda pattern: pattern.confidence, reverse=True)[0] if all_p else None
                history = deque(self._history, maxlen=self._history.maxlen)
                if best is not None and (not history or history[0].name != best.name):
                    # History is a recorded event, not an alias of current state.
                    history.appendleft(copy.deepcopy(best))
            except Exception as exc:
                self._tick = {}
                self._scan_res = {}
                self._account = {}
                self._ctx_map = {}
                self._intelligence = {"ready":False}
                self._radar = {}
                self._candle_matrix = {}
                self._input_error = "Input update rejected: " + type(exc).__name__
                self._scan_count += 1
                _LOG.exception("Desktop input update rejected; current state invalidated")
                return
            (self._tick, self._scan_res, self._account, self._ctx_map,
             self._intelligence, self._radar, self._candle_matrix) = owned
            self._history = history
            self._input_error = None
            self._scan_count += 1

    def start(self):
        """Launch GUI in its own thread."""
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        self.root = tk.Tk()
        self.root.title("BTCUSD Pattern Scanner — Sampled Analysis")
        self.root.configure(bg=BG)
        self.root.geometry("1280x820")
        self.root.minsize(1000, 700)
        self.root.resizable(True, True)

        # Icon-like title bar color (Windows)
        try:
            self.root.iconbitmap(default="")
        except Exception:
            pass

        self._build_ui()
        self._schedule_refresh()
        self.running = True
        self.root.mainloop()

    # ── UI Construction ──────────────────────────────────────

    def _build_ui(self):
        root = self.root

        # ── Top bar ──────────────────────────────────────────
        topbar = tk.Frame(root, bg=BG2, height=64)
        topbar.pack(fill="x", padx=0, pady=0)
        topbar.pack_propagate(False)

        self.lbl_symbol = tk.Label(topbar, text="BTC / USD",
                                   font=("Consolas", 22, "bold"),
                                   fg=BTC, bg=BG2)
        self.lbl_symbol.pack(side="left", padx=20, pady=10)

        self.lbl_price = tk.Label(topbar, text="$-.--",
                                  font=("Consolas", 26, "bold"),
                                  fg=WHITE, bg=BG2)
        self.lbl_price.pack(side="left", padx=8)

        self.lbl_chg = tk.Label(topbar, text="Change: —",
                                font=("Consolas", 13),
                                fg=GREEN, bg=BG2)
        self.lbl_chg.pack(side="left", padx=4)

        self.lbl_spread = tk.Label(topbar, text="Spread: -",
                                   font=("Consolas", 11),
                                   fg=GREY, bg=BG2)
        self.lbl_spread.pack(side="left", padx=20)

        self.btn_export = tk.Button(
            topbar, text="EXPORT AI TXT → DESKTOP",
            command=self._export_ai_text,
            font=("Consolas", 9, "bold"), fg=BG, bg=BTC,
            activeforeground=BG, activebackground=WHITE,
            relief="flat", padx=10, pady=7, cursor="hand2",
        )
        self.btn_export.pack(side="left", padx=8)

        # Right side of topbar
        right_top = tk.Frame(topbar, bg=BG2)
        right_top.pack(side="right", padx=16)

        self.lbl_time = tk.Label(right_top, text="--:--:--",
                                 font=("Consolas", 12), fg=GREY, bg=BG2)
        self.lbl_time.pack(anchor="e")

        self.lbl_scans = tk.Label(right_top, text="Scans: 0",
                                  font=("Consolas", 10), fg=GREY, bg=BG2)
        self.lbl_scans.pack(anchor="e")

        self.lbl_uptime = tk.Label(right_top, text="Uptime: 0:00:00",
                                   font=("Consolas", 10), fg=GREY, bg=BG2)
        self.lbl_uptime.pack(anchor="e")

        # ── Account strip ─────────────────────────────────────
        accbar = tk.Frame(root, bg=BG3, height=26)
        accbar.pack(fill="x")
        accbar.pack_propagate(False)

        self.lbl_acc = tk.Label(accbar,
                                text="Connecting to MT5...",
                                font=("Consolas", 10), fg=GREY, bg=BG3)
        self.lbl_acc.pack(side="left", padx=16, pady=3)

        # ── Bias bar ──────────────────────────────────────────
        biasbar = tk.Frame(root, bg=BG2, height=40)
        biasbar.pack(fill="x")
        biasbar.pack_propagate(False)

        tk.Label(biasbar, text="SIGNAL BIAS", font=("Consolas", 10, "bold"),
                 fg=GREY, bg=BG2).pack(side="left", padx=16, pady=8)

        self.lbl_bias = tk.Label(biasbar, text="SCANNING...",
                                 font=("Consolas", 13, "bold"),
                                 fg=WHITE, bg=BG2)
        self.lbl_bias.pack(side="left", padx=8)

        self.lbl_bias_counts = tk.Label(biasbar, text="",
                                        font=("Consolas", 11), fg=GREY, bg=BG2)
        self.lbl_bias_counts.pack(side="left", padx=8)

        # TF badges
        self.tf_frames: dict[str, tk.Label] = {}
        self.tf_box = tk.Frame(biasbar, bg=BG2)
        self.tf_box.pack(side="right", padx=12)

        # ── Bitcoin intelligence strip ───────────────────────
        intelbar = tk.Frame(root, bg=BG3, height=34)
        intelbar.pack(fill="x")
        intelbar.pack_propagate(False)
        tk.Label(intelbar, text="RECORDED BTC INTELLIGENCE", font=("Consolas", 9, "bold"),
                 fg=CYAN, bg=BG3).pack(side="left", padx=(16,8), pady=6)
        self.lbl_intel = tk.Label(intelbar, text="WAITING FOR ANALYSIS",
                                  font=("Consolas", 10, "bold"), fg=GREY, bg=BG3)
        self.lbl_intel.pack(side="left", padx=4)
        self.lbl_psych = tk.Label(intelbar, text="Psychology: —  Risk: —",
                                  font=("Consolas", 9), fg=GREY, bg=BG3)
        self.lbl_psych.pack(side="left", padx=14)
        self.lbl_sources = tk.Label(intelbar, text="Sources unavailable",
                                    font=("Consolas", 9), fg=GREY, bg=BG3)
        self.lbl_sources.pack(side="right", padx=16)

        # ── Main body (3 columns) ─────────────────────────────
        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, padx=8, pady=6)

        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)
        body.columnconfigure(2, weight=2)
        body.rowconfigure(0, weight=1)

        # LEFT — Signals table
        left_card, left = self._card(body, "RECORDED SIGNALS  (score, not entry authorization)")
        left_card.grid(row=0, column=0, sticky="nsew", padx=(0, 4), pady=0)
        self._build_signals_table(left)

        # MIDDLE — Trade guidance
        mid_card, mid = self._card(body, "RECORDED SETUP CONTEXT")
        mid_card.grid(row=0, column=1, sticky="nsew", padx=4, pady=0)
        self._build_guidance(mid)

        # RIGHT — Upcoming setup radar and alert history
        right_card, right = self._card(body, "TRADE RADAR · UPCOMING / ALERT HISTORY")
        right_card.grid(row=0, column=2, sticky="nsew", padx=(4, 0), pady=0)
        self._build_history(right)

        # ── Status bar ────────────────────────────────────────
        statusbar = tk.Frame(root, bg=BG3, height=22)
        statusbar.pack(fill="x", side="bottom")
        statusbar.pack_propagate(False)

        self.lbl_status = tk.Label(statusbar,
                                   text="● Connecting...",
                                   font=("Consolas", 9), fg=BTC, bg=BG3)
        self.lbl_status.pack(side="left", padx=12, pady=2)

        self.lbl_logfile = tk.Label(statusbar,
                                    text="Log: logs/signals_YYYYMMDD.log",
                                    font=("Consolas", 9), fg=GREY, bg=BG3)
        self.lbl_logfile.pack(side="right", padx=12)

    def _export_ai_text(self):
        try:
            path=export_latest_to_desktop()
            self.lbl_status.config(text=f"✓ AI export saved: {path.name}",fg=GREEN)
            messagebox.showinfo(
                "BTCUSD AI Analysis Export",
                f"Complete analysis TXT saved to Desktop:\n\n{path}",
            )
        except Exception as exc:
            messagebox.showerror("Export not ready",str(exc))

    def _card(self, parent, title: str) -> tuple[tk.Frame, tk.Frame]:
        outer = tk.Frame(parent, bg=BORDER, bd=0)
        title_bar = tk.Frame(outer, bg=BG3)
        title_bar.pack(fill="x")
        tk.Label(title_bar, text=title,
                 font=("Consolas", 10, "bold"),
                 fg=CYAN, bg=BG3).pack(side="left", padx=10, pady=5)
        inner = tk.Frame(outer, bg=BG2)
        inner.pack(fill="both", expand=True, padx=1, pady=(0, 1))
        return outer, inner

    # ── Signals table ────────────────────────────────────────

    def _build_signals_table(self, parent: tk.Frame):
        cols = ("sig", "tf", "pattern", "conf", "entry", "sl", "tp", "rr")
        headers = ("Signal", "TF", "Pattern", "Score", "Entry", "SL", "TP", "R:R")

        style = ttk.Style()
        style.theme_use("default")
        style.configure("Dark.Treeview",
                         background=BG2, foreground=WHITE2,
                         fieldbackground=BG2, rowheight=28,
                         font=("Consolas", 10))
        style.configure("Dark.Treeview.Heading",
                         background=BG3, foreground=GREY,
                         font=("Consolas", 9, "bold"), relief="flat")
        style.map("Dark.Treeview",
                  background=[("selected", BG3)],
                  foreground=[("selected", WHITE)])

        self.tree = ttk.Treeview(parent, columns=cols, show="headings",
                                  style="Dark.Treeview", selectmode="browse")

        widths = [60, 45, 200, 55, 85, 85, 85, 50]
        for col, hdr, w in zip(cols, headers, widths, strict=True):
            self.tree.heading(col, text=hdr)
            self.tree.column(col, width=w, anchor="center" if col in ("sig","tf","conf","rr") else "e")

        # Tag colors
        self.tree.tag_configure("buy",     foreground=GREEN)
        self.tree.tag_configure("sell",    foreground=RED)
        self.tree.tag_configure("neutral", foreground=BTC)
        self.tree.tag_configure("chart",   foreground=BTC)
        self.tree.tag_configure("candle",  foreground=BLUE)
        self.tree.tag_configure("sr",      foreground=PURPLE)
        self.tree.tag_configure("ind",     foreground=CYAN)
        self.tree.tag_configure("vol",     foreground=GREEN)

        vsb = ttk.Scrollbar(parent, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)

        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        # Notes panel below
        self.notes_var = tk.StringVar(value="Select a recorded row — not trade authorization")
        notes_frame = tk.Frame(parent, bg=BG3, height=50)
        notes_frame.pack(fill="x", side="bottom")
        notes_frame.pack_propagate(False)
        tk.Label(notes_frame, textvariable=self.notes_var,
                 font=("Consolas", 10), fg=WHITE2, bg=BG3,
                 wraplength=560, justify="left").pack(padx=10, pady=6, anchor="w")

        self.tree.bind("<<TreeviewSelect>>", self._on_select)

    def _on_select(self, event):
        self.notes_var.set("No current selection — recorded rows only")
        sel = self.tree.selection()
        if not sel or not self.tree.exists(sel[0]):
            return
        item = self.tree.item(sel[0])
        vals = item["values"]
        if vals and len(vals) >= 8:
            self.notes_var.set(f"Recorded row — Entry {vals[4]}  |  SL {vals[5]}  |  TP {vals[6]}  |  R:R {vals[7]}  |  Not trade authorization")

    # ── Guidance panel ──────────────────────────────────────

    def _build_guidance(self, parent: tk.Frame):
        self.guide_direction = tk.Label(parent, text="SCANNING...",
                                        font=("Consolas", 20, "bold"),
                                        fg=WHITE, bg=BG2)
        self.guide_direction.pack(pady=(16, 4))

        self.guide_reason = tk.Label(parent, text="Waiting for data...",
                                     font=("Consolas", 10), fg=GREY, bg=BG2,
                                     wraplength=260, justify="center")
        self.guide_reason.pack(pady=(0, 14))

        # 20-bar deep context panel
        sep_ctx = tk.Frame(parent, bg=BORDER, height=1)
        sep_ctx.pack(fill="x", padx=12, pady=2)
        tk.Label(parent, text="20-BAR DEEP CONTEXT",
                 font=("Consolas", 8, "bold"), fg=GREY, bg=BG2).pack(pady=(4, 0))
        self.guide_context = tk.Label(parent, text="Analysing 20 candles...",
                                      font=("Consolas", 8), fg=BTC, bg=BG2,
                                      wraplength=280, justify="left", anchor="w")
        self.guide_context.pack(fill="x", padx=12, pady=(2, 8))
        sep = tk.Frame(parent, bg=BORDER, height=1)
        sep.pack(fill="x", padx=12, pady=4)

        # Best trade box
        tk.Label(parent, text="RECORDED TOP SETUP — not order advice",
                 font=("Consolas", 9, "bold"), fg=GREY, bg=BG2).pack(pady=(8, 2))

        self.best_frame = tk.Frame(parent, bg=BG3, bd=0)
        self.best_frame.pack(fill="x", padx=12, pady=4)

        self.best_sig   = tk.Label(self.best_frame, text="—",
                                   font=("Consolas", 14, "bold"), fg=WHITE, bg=BG3)
        self.best_sig.pack(pady=(8, 0))

        self.best_name  = tk.Label(self.best_frame, text="",
                                   font=("Consolas", 11), fg=WHITE2, bg=BG3)
        self.best_name.pack()

        self.best_tf    = tk.Label(self.best_frame, text="",
                                   font=("Consolas", 10), fg=GREY, bg=BG3)
        self.best_tf.pack()

        sep2 = tk.Frame(self.best_frame, bg=BORDER, height=1)
        sep2.pack(fill="x", padx=8, pady=6)

        levels_frame = tk.Frame(self.best_frame, bg=BG3)
        levels_frame.pack(fill="x", padx=12, pady=(0, 6))
        levels_frame.columnconfigure(0, weight=1)
        levels_frame.columnconfigure(1, weight=1)

        def kv_row(row, label, var, fg=WHITE2):
            tk.Label(levels_frame, text=label, font=("Consolas", 9),
                     fg=GREY, bg=BG3).grid(row=row, column=0, sticky="w", pady=1)
            lbl = tk.Label(levels_frame, textvariable=var, font=("Consolas", 9, "bold"),
                           fg=fg, bg=BG3)
            lbl.grid(row=row, column=1, sticky="e", pady=1)
            return lbl

        self._b_entry = tk.StringVar(value="—")
        self._b_sl    = tk.StringVar(value="—")
        self._b_tp    = tk.StringVar(value="—")
        self._b_rr    = tk.StringVar(value="—")
        self._b_conf  = tk.StringVar(value="—")

        kv_row(0, "Entry",       self._b_entry)
        self._sl_lbl = kv_row(1, "Stop Loss",   self._b_sl, RED)
        self._tp_lbl = kv_row(2, "Take Profit", self._b_tp, GREEN)
        kv_row(3, "R : R",       self._b_rr)
        kv_row(4, "Ranking score",  self._b_conf)

        # Stats summary
        sep3 = tk.Frame(parent, bg=BORDER, height=1)
        sep3.pack(fill="x", padx=12, pady=8)

        tk.Label(parent, text="PATTERN BREAKDOWN",
                 font=("Consolas", 9, "bold"), fg=GREY, bg=BG2).pack(pady=(0, 4))

        stats_grid = tk.Frame(parent, bg=BG2)
        stats_grid.pack(fill="x", padx=12)
        stats_grid.columnconfigure(0, weight=1)
        stats_grid.columnconfigure(1, weight=1)

        self._stat_vars = {}
        labels = [
            ("Chart", PatternType.CHART, BTC),
            ("Candle", PatternType.CANDLE, BLUE),
            ("S/R", PatternType.SR, PURPLE),
            ("Indicator", PatternType.INDICATOR, CYAN),
            ("Volume", PatternType.VOLUME, GREEN),
        ]
        for i, (name, ptype, color) in enumerate(labels):
            tk.Label(stats_grid, text=name, font=("Consolas", 9),
                     fg=color, bg=BG2).grid(row=i, column=0, sticky="w", pady=1)
            v = tk.StringVar(value="0")
            self._stat_vars[ptype] = v
            tk.Label(stats_grid, textvariable=v, font=("Consolas", 9, "bold"),
                     fg=WHITE2, bg=BG2).grid(row=i, column=1, sticky="e", pady=1)

    # ── History panel ────────────────────────────────────────

    def _build_history(self, parent: tk.Frame):
        self.hist_text = tk.Text(parent, bg=BG2, fg=WHITE2,
                                 font=("Consolas", 9),
                                 state="disabled", wrap="word",
                                 relief="flat", padx=8, pady=6,
                                 insertbackground=WHITE)
        vsb = tk.Scrollbar(parent, command=self.hist_text.yview, bg=BG3)
        self.hist_text.configure(yscrollcommand=vsb.set)
        self.hist_text.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        # Text tags
        self.hist_text.tag_configure("buy",    foreground=GREEN)
        self.hist_text.tag_configure("sell",   foreground=RED)
        self.hist_text.tag_configure("watch",  foreground=BTC)
        self.hist_text.tag_configure("grey",   foreground=GREY)
        self.hist_text.tag_configure("white",  foreground=WHITE)
        self.hist_text.tag_configure("dim",    foreground=GREY)
        self.hist_text.tag_configure("Bitcoin",   foreground=BTC)
        self.hist_text.tag_configure("cyan",   foreground=CYAN)
        self.hist_text.tag_configure("sep",    foreground=BORDER)

    # ── Refresh cycle ────────────────────────────────────────

    def _schedule_refresh(self):
        self.root.after(500, self._refresh)

    def _refresh(self):
        history = []
        try:
            with self._lock:
                # Renderers receive an owned frame, never mutable owner objects.
                (tick, scan_res, account, scan_c, history, ctx_map,
                 intelligence, radar, candle_matrix, input_error) = copy.deepcopy((
                    dict(self._tick), {k:list(v) for k,v in self._scan_res.items()},
                    dict(self._account), self._scan_count, list(self._history),
                    dict(self._ctx_map), dict(self._intelligence), dict(self._radar),
                    dict(self._candle_matrix), self._input_error))

            quote = validate_live_quote(tick)
            reason = input_error or (None if quote["accepted"] else quote["reason"])
            if reason is None and intelligence:
                analysis = evidence_freshness(intelligence)
                if not analysis["ready"]:
                    reason = analysis["reason"]
            if reason is not None:
                self._clear_live_view(reason, history)
                return

            scan_res, display_check = filter_display_signals(
                scan_res, bid=tick["bid"], ask=tick["ask"], as_of=datetime.now(timezone.utc))
            self._refresh_topbar(tick, scan_c)
            self._refresh_account(account)
            self._refresh_bias(scan_res, ctx_map)
            self._refresh_intelligence(intelligence)
            self._refresh_signals(scan_res)
            self._refresh_guidance(scan_res, ctx_map)
            self.guide_reason.config(text=(
                f"Recorded snapshot: {display_check['checked']} lifecycle-checked, "
                f"{display_check['legacy_unverified']} legacy/unverified, "
                f"{display_check['withheld']} withheld. Not trade authorization."))
            self._refresh_history(history, radar, candle_matrix)
            self._refresh_status(tick)

        except Exception as e:
            self._clear_live_view("Display refresh failed: " + type(e).__name__, history)
            _LOG.exception("Desktop refresh failed; live-looking fields invalidated")
        finally:
            self._schedule_refresh()

    def _clear_live_view(self, reason, history=()):
        """Best-effort invalidation: one broken widget cannot retain the rest."""
        failures = []
        def attempt(action):
            try:
                action()
            except Exception as exc:
                failures.append(type(exc).__name__)
        attempt(lambda: self.lbl_status.config(text="● UNAVAILABLE — " + reason, fg=RED))
        labels = {
            "lbl_price":"$—", "lbl_spread":"Spread: —", "lbl_chg":"Change: —",
            "lbl_acc":"Account unavailable", "lbl_bias":"UNAVAILABLE",
            "lbl_bias_counts":"Current signals unavailable", "lbl_intel":"Analysis unavailable",
            "lbl_psych":"Psychology/risk unavailable", "lbl_sources":"Sources unavailable",
            "guide_direction":"UNAVAILABLE", "guide_reason":reason,
            "guide_context":"Context unavailable", "best_sig":"—",
            "best_name":"No current setup", "best_tf":"—",
        }
        for name, text in labels.items():
            attempt(lambda name=name,text=text: getattr(self,name).config(text=text, fg=GREY))
        for name in ("_b_entry","_b_sl","_b_tp","_b_rr","_b_conf"):
            attempt(lambda name=name: getattr(self,name).set("—"))
        if hasattr(self, "notes_var"):
            attempt(lambda: self.notes_var.set("No current selection — recorded rows only"))
        items = []
        attempt(lambda: items.extend(self.tree.get_children()))
        for item in items:
            attempt(lambda item=item: self.tree.delete(item))
        children = []
        attempt(lambda: children.extend(self.tf_box.winfo_children()))
        for child in children:
            attempt(child.destroy)
        variables = []
        attempt(lambda: variables.extend(self._stat_vars.values()))
        for var in variables:
            attempt(lambda var=var: var.set("—"))
        attempt(lambda: self._refresh_history(list(history), {"ready":False}, {"ready":False}))
        self._last_view_error = {"reason":reason, "cleanup_failures":failures}
        if failures:
            _LOG.error("Desktop invalidation had widget failures: %s", ", ".join(failures))

    def _refresh_topbar(self, tick: dict, scan_c: int):
        cur = tick.get("mid", 0)
        if cur:
            self.lbl_price.config(text=f"${cur:,.2f}")
            spread = tick.get("spread", 0)
            self.lbl_spread.config(text=f"Spread: {spread:.2f}")
        else:
            self.lbl_price.config(text="$—")
            self.lbl_spread.config(text="Spread: —")
        self.lbl_chg.config(text="Change: —")  # No price-change measurement is supplied.

        self.lbl_time.config(text=datetime.now().strftime("%H:%M:%S"))
        self.lbl_scans.config(text=f"Scans: {scan_c}")

        up = int(time.time() - self._start_time)
        h, m, s = up//3600, (up%3600)//60, up%60
        self.lbl_uptime.config(text=f"Uptime: {h:02d}:{m:02d}:{s:02d}")

    def _refresh_account(self, account: dict):
        if not account:
            self.lbl_acc.config(text="Account unavailable")
            return
        if any(not finite_number(account.get(name)) for name in ("equity","profit","free_margin")):
            raise ValueError("Invalid account display metrics")
        eq  = account.get("equity", 0)
        pl  = account.get("profit", 0)
        fm  = account.get("free_margin", 0)
        srv = account.get("server", "")
        lev = account.get("leverage", "")
        pl_s = f"+${pl:,.2f}" if pl >= 0 else f"-${abs(pl):,.2f}"
        self.lbl_acc.config(
            text=f"Equity: ${eq:,.2f}   P&L: {pl_s}   Free Margin: ${fm:,.2f}   {srv}  1:{lev}"
        )

    def _refresh_bias(self, scan_res: dict, ctx_map: dict = None):
        all_p = [p for ps in scan_res.values() for p in ps]
        buy_c  = sum(1 for p in all_p if p.direction == Direction.BULLISH)
        sell_c = sum(1 for p in all_p if p.direction == Direction.BEARISH)
        total  = len(all_p)

        if buy_c > sell_c + 3:
            bias, color = "BULLISH ▲", GREEN
        elif sell_c > buy_c + 3:
            bias, color = "BEARISH ▼", RED
        elif total == 0:
            bias, color = "SCANNING...", GREY
        else:
            bias, color = "MIXED — WAIT", BTC

        self.lbl_bias.config(text=bias, fg=color)
        self.lbl_bias_counts.config(
            text=f"  {buy_c} BUY  ·  {sell_c} SELL  ·  {total} total patterns"
        )

        # TF badges
        for w in self.tf_box.winfo_children():
            w.destroy()
        for tf, patterns in scan_res.items():
            b = sum(1 for p in patterns if p.direction==Direction.BULLISH)
            s = sum(1 for p in patterns if p.direction==Direction.BEARISH)
            clr = GREEN if b > s else RED if s > b else GREY
            ctx = ctx_map.get(tf) if ctx_map else None
            grade_txt = f"[{ctx.grade}]" if ctx else ""
            trend_txt = f" {ctx.trend_dir[:3]}" if ctx else ""
            tk.Label(self.tf_box, text=f" {tf}{grade_txt}{trend_txt} ",
                     font=("Consolas", 9, "bold"), fg=clr,
                     bg=BG3, relief="flat", padx=4).pack(side="left", padx=2)

    def _refresh_intelligence(self, intel: dict):
        if not intel or not evidence_freshness(intel)["ready"]:
            self.lbl_intel.config(text="Analysis unavailable", fg=GREY)
            self.lbl_psych.config(text="Psychology/risk unavailable", fg=GREY)
            self.lbl_sources.config(text="Sources unavailable")
            return
        validate_intelligence(intel)
        bias=intel.get("bias","UNAVAILABLE"); conf=float(intel.get("confidence",0) or 0)
        color=GREEN if bias=="BULLISH" else RED if bias=="BEARISH" else BTC
        self.lbl_intel.config(text=f"{bias}  {conf:.0f}%  Score {float(intel.get('composite_score',0)):+.1f}",fg=color)
        psych=str(intel.get("psychology","UNAVAILABLE")).replace("_"," ")
        regime=str(intel.get("market_regime","UNAVAILABLE")).replace("_"," ")
        risk=str(intel.get("risk_state","UNAVAILABLE"))
        rcolor=RED if risk=="HIGH" else BTC if risk=="ELEVATED" else GREEN if risk=="NORMAL" else GREY
        self.lbl_psych.config(text=f"{regime} | Psychology: {psych} | Risk: {risk}",fg=rcolor)
        self.lbl_sources.config(
            text=f"{intel.get('decision_state','UNAVAILABLE')} | Risk {float(intel.get('advisory_risk_multiplier',0)):.2f}x "
                 f"| Public: {intel.get('public_sources','unavailable')} | Data {float(intel.get('data_quality',0)):.0f}%"
        )

    def _refresh_signals(self, scan_res: dict):
        all_p = sorted(
            [p for ps in scan_res.values() for p in ps],
            key=lambda p: p.confidence, reverse=True
        )

        # A redraw removes selection; never retain a previous row's details.
        if hasattr(self, "notes_var"):
            self.notes_var.set("No current selection — recorded rows only")
        # Clear table
        for item in self.tree.get_children():
            self.tree.delete(item)

        seen = set()
        for p in all_p:
            if p.name in seen:
                continue
            seen.add(p.name)

            tag = ("buy" if p.direction==Direction.BULLISH else
                   "sell" if p.direction==Direction.BEARISH else "neutral")

            self.tree.insert("", "end",
                values=(
                    p.signal,
                    p.timeframe,
                    p.name,
                    f"score {p.confidence:.0f}",
                    f"${p.entry:,.2f}",
                    f"${p.stop_loss:,.2f}",
                    f"${p.take_profit:,.2f}",
                    f"1:{p.rr}"
                ),
                tags=(tag,)
            )

    def _refresh_guidance(self, scan_res: dict, ctx_map: dict = None):
        all_p = sorted(
            [p for ps in scan_res.values() for p in ps],
            key=lambda p: p.confidence, reverse=True
        )

        bull = [p for p in all_p if p.direction==Direction.BULLISH]
        bear = [p for p in all_p if p.direction==Direction.BEARISH]

        if bull and bear:
            bc, rc = bull[0].confidence, bear[0].confidence
            if bc > rc + 10:
                direction, color, reason = "LEAN LONG ▲", GREEN, f"Buy signals stronger ({bc:.0f}% vs {rc:.0f}%)"
            elif rc > bc + 10:
                direction, color, reason = "LEAN SHORT ▼", RED, f"Sell signals stronger ({rc:.0f}% vs {bc:.0f}%)"
            else:
                direction, color, reason = "MIXED — WAIT", BTC, f"Buy/Sell balanced ({bc:.0f}% vs {rc:.0f}%). No clear edge."
        elif bull:
            direction, color, reason = "LEAN LONG ▲", GREEN, "Only buy signals active."
        elif bear:
            direction, color, reason = "LEAN SHORT ▼", RED, "Only sell signals active."
        else:
            direction, color, reason = "SCANNING...", GREY, "No patterns yet."

        self.guide_direction.config(text=direction, fg=color)
        self.guide_reason.config(text=reason)

        # 20-bar context — show in guidance if available
        best_ctx = None
        if ctx_map:
            for tf in ["H1","M15","M5","M1"]:
                if tf in ctx_map and ctx_map[tf].grade in ("A","B"):
                    best_ctx = ctx_map[tf]; break
            if best_ctx is None:
                best_ctx = next(iter(ctx_map.values()), None)
        if best_ctx and hasattr(self, "guide_context"):
            gc = best_ctx.grade
            nl = "\n"
            ctx_text = (
                "20-bar Grade " + gc + ": " + best_ctx.trend_dir + " | " + best_ctx.momentum + " | "
                "RSI " + str(round(best_ctx.rsi)) + " | " + best_ctx.wick_pressure + " | ATR " + str(round(best_ctx.atr,1)) + nl
                + best_ctx.entry_advice[:90] + nl
                + best_ctx.risk_note
            )
            self.guide_context.config(text=ctx_text)

        else:
            self.guide_context.config(text="Context unavailable")

        # Best trade
        if all_p:
            best = all_p[0]
            bc   = dir_color(best.direction)
            self.best_sig.config(text=f"● {best.signal}", fg=bc)
            self.best_name.config(text=best.name, fg=bc)
            self.best_tf.config(text=f"[{best.timeframe}]  ranking score {best.confidence:.0f}")
            self._b_entry.set(f"${best.entry:,.2f}")
            self._b_sl.set(f"${best.stop_loss:,.2f}")
            self._b_tp.set(f"${best.take_profit:,.2f}")
            self._b_rr.set(f"1:{best.rr}")
            self._b_conf.set(f"{best.confidence:.0f} (not probability)")
        else:
            self.best_sig.config(text="—", fg=GREY)
            self.best_name.config(text="No current setup", fg=GREY)
            self.best_tf.config(text="—")
            for var in (self._b_entry,self._b_sl,self._b_tp,self._b_rr,self._b_conf):
                var.set("—")

        # Stats
        ptype_counts = {}
        for p in all_p:
            ptype_counts[p.ptype] = ptype_counts.get(p.ptype, 0) + 1
        for ptype, var in self._stat_vars.items():
            var.set(str(ptype_counts.get(ptype, 0)))

    def _refresh_history(self, history: list, radar: dict = None,
                         candle_matrix: dict = None):
        self.hist_text.config(state="normal")
        try:
            self.hist_text.delete("1.0", "end")
            matrix=candle_matrix or {}
            radar=radar or {}
            matrix_ready = bool(matrix) and evidence_freshness(matrix)["ready"]
            radar_ready = bool(radar) and evidence_freshness(radar)["ready"]
            if matrix_ready:
                validate_matrix(matrix)
            if radar_ready:
                validate_radar(radar)
            self.hist_text.insert("end", "UPCOMING SETUP RADAR\n", "Bitcoin")
            if matrix_ready:
                self.hist_text.insert(
                    "end", f"Candle matrix: {matrix['consensus_bias']} {matrix['consensus_score']:+.1f} | "
                    f"coverage {matrix['coverage_pct']:.0f}%\n", "cyan")
            else:
                self.hist_text.insert("end", "Candle matrix unavailable\n", "grey")
            candidates=radar["candidates"] if radar_ready else []
            if not radar_ready:
                self.hist_text.insert("end", "Radar unavailable\n", "grey")
            elif not candidates:
                self.hist_text.insert("end", "No pre-confirmation setups ready.\n", "grey")
            for row in candidates[:6]:
                tag="buy" if row.get("direction")=="BUY" else "sell"
                blocked=" · BLOCKED" if row.get("blockers") else ""
                self.hist_text.insert(
                    "end",
                    f"{row.get('stage','WATCH'):<7} {row.get('direction')} "
                    f"{row.get('timeframe')} {row.get('readiness',0):.0f}%{blocked}\n",
                    tag,
                )
                self.hist_text.insert(
                    "end",
                    f"  {row.get('setup')} · trigger ${row.get('trigger',0):,.2f}\n",
                    "white",
                )
                self.hist_text.insert(
                    "end", f"  {row.get('estimated_window','')}\n", "dim"
                )
            self.hist_text.insert("end", "WATCHLIST ONLY — confirmation still required\n", "grey")
            self.hist_text.insert("end", "═" * 44 + "\nALERT HISTORY (historical, not current signals)\n", "sep")
            for p in history[:40]:
                ts  = p.timestamp.strftime("%H:%M:%S")
                tag = ("buy" if p.direction==Direction.BULLISH else
                       "sell" if p.direction==Direction.BEARISH else "watch")
    
                self.hist_text.insert("end", f"[{ts}] ", "dim")
                self.hist_text.insert("end", f"{p.signal:<4}", tag)
                self.hist_text.insert("end", f" {p.timeframe} ", "cyan")
                self.hist_text.insert("end", f"{p.name}\n", tag)
                self.hist_text.insert("end",
                    f"         E:${p.entry:,.2f} SL:${p.stop_loss:,.2f} TP:${p.take_profit:,.2f}\n",
                    "dim")
                self.hist_text.insert("end", "         " + p.notes[:52] + "\n", "grey")
                self.hist_text.insert("end", "─" * 44 + "\n", "sep")
        finally:
            self.hist_text.config(state="disabled")

    def _refresh_status(self, tick: dict):
        gate = validate_live_quote(tick)
        if gate["accepted"]:
            t = tick["time"]
            self.lbl_status.config(
                text=f"● FRESH QUOTE — sampled {t.strftime('%H:%M:%S')} (display only)",
                fg=GREEN,
            )
            self.lbl_logfile.config(text=f"Log: logs/signals_{datetime.now().strftime('%Y%m%d')}.log")
        else:
            self.lbl_status.config(text="● UNAVAILABLE — " + gate["reason"], fg=RED)


# ─────────────────────────────────────────────────────────────
#  Standalone test (without MT5)
# ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import random
    from patterns import Pattern, Direction, PatternType
    from datetime import datetime

    dash = GUIDashboard()
    dash.start()

    # Simulate data feed
    def simulate():
        price = 4848.0
        tfs   = ["M1","M5","M15","H1"]
        names = ["Evening Star","Double Top","Hammer","EMA Bullish Stack",
                 "RSI Oversold","MACD Bullish Crossover","Bullish Engulfing",
                 "Support $4835.00","Resistance $4880.00","Volume Spike (2.3σ)"]
        dirs  = [Direction.BEARISH,Direction.BEARISH,Direction.BULLISH,Direction.BULLISH,
                 Direction.BULLISH,Direction.BULLISH,Direction.BULLISH,
                 Direction.BULLISH,Direction.BEARISH,Direction.BEARISH]
        ptypes = [PatternType.CANDLE,PatternType.CHART,PatternType.CANDLE,PatternType.INDICATOR,
                  PatternType.INDICATOR,PatternType.INDICATOR,PatternType.CANDLE,
                  PatternType.SR,PatternType.SR,PatternType.VOLUME]

        while True:
            price += random.uniform(-2, 2)
            tick = {"mid": price, "bid": price-0.3, "ask": price+0.3,
                    "spread": 0.6, "time": datetime.now(timezone.utc)}
            account = {"equity":12500, "profit": random.uniform(-50,200),
                       "free_margin":11000, "server":"Demo-US", "leverage":200}

            scan_res = {}
            for tf in tfs:
                patterns = []
                for i in random.sample(range(len(names)), k=random.randint(2,5)):
                    conf = random.uniform(65, 90)
                    d    = dirs[i]
                    sl   = price + (1.5*13 if d==Direction.BEARISH else -1.5*13)
                    tp   = price - (3*13 if d==Direction.BEARISH else -3*13)
                    patterns.append(Pattern(
                        name=names[i], ptype=ptypes[i], direction=d,
                        confidence=conf, timeframe=tf, timestamp=datetime.now(timezone.utc),
                        entry=price, stop_loss=sl, take_profit=tp,
                        notes="Simulated signal for testing"
                    ))
                scan_res[tf] = patterns

            dash.update(tick, scan_res, account)
            time.sleep(2)

    t = threading.Thread(target=simulate, daemon=True)
    t.start()
    time.sleep(999999)
