# BTCUSD Desktop v3.9.100 — research and setup visual improvements

## Opportunity radar
- Restrained slate surfaces, consistent typography and spacing, less decorative noise, and a balanced watchlist-first layout. Context panels follow the watchlist instead of leaving a long empty desktop column.
- Candidate price levels use readable two-column groups, falling back to a single column at the narrowest widths. Long workflow tags and prices wrap without clipping. Exact values and ranking logic are unchanged.
- Timeframe, Direction and Grade filters now have visible associated labels and native dropdown arrows. Unavailable heatmap cells retain readable text instead of fading the whole cell.
- Ranking-not-probability and research-only boundaries remain explicit. Existing stale-packet/publication checks are unchanged.

## Navigation
Legacy Advanced analysis, Opportunity radar, Chart studio and Research pages now use the same route labels. The BTCUSD Workspace brand correctly returns to /workspace rather than /. Each page retains one current-page indicator and sticky navigation. The workspace now includes an Opportunity radar link. Controls have visible focus and at least 44px target height.

## Demo setup
- Clear account, per-trade, daily-limit and review sections with associated field help, consistent input/button styling and readable disabled controls.
- A display-only expandable “What happens when you press Start?” explanation describes revalidation and how to stop new entries. Opening it performs no action.
- Existing numeric constraints, defaults, review requirement, CSP, native bridge script, account identity confirmation, pending locks, rejection recovery and committed state are unchanged. No automatic arming or risk/execution change.

## Verification and upgrade
2,942 Python tests and 875 browser scenarios passed against a clean ZIP extraction; 62 browser checks are new. Baseline/patched synthetic layout probes reproduced and verified the radar fixes. Eleven final synthetic visual captures were individually inspected. See V3.9.100_DESKTOP_AUDIT.md for scope and evidence.

No broker orders were placed. Native Windows/WebView2 and actual MT5 DEMO acceptance remain outstanding. Browser fixture success is not profitability, error-free operation or live-readiness certification. Stop and back up before upgrading. Follow START_HERE.md, PAPER_AND_RECOVERY.md and LOCAL_DEMO_ACCEPTANCE.md; preserve consistent history, execution journals and matching daily-risk anchors. No schema migration is introduced.
