# Round 64 — calendar validation, paper evidence and setup guidance

This is the full merged package based on Round 63, with targeted changes below. It is still based on v3.9.102-btc, not a new MT5-certified release. Earlier release notes and support files remain as historical evidence.

## Technical investigation and repairs

### Manual news-calendar values could silently bypass the impact filter

The demo gate previously accepted any non-empty impact string. An event labelled `HGIH` rather than `HIGH` could therefore be ignored as non-blocking. Before evaluation, the demo trader now checks **every row** for a currency code that normalizes to three ASCII letters and an impact of `HIGH`, `MEDIUM` or `LOW` (case and surrounding whitespace are normalized by the existing parser). Invalid values, including old or unrelated-currency rows, block demo arming or the current send check. Correct the source file deliberately and review it again; do not remove events just to bypass a block. Recorded HIGH USD/BTC events retain the existing inclusive 30-minute window on either side.

This format check is intentionally stricter than previous versions and can reject calendars that used custom impact labels. It applies to demo execution; the shared research loader is unchanged. The validation cannot identify all three-letter typos (`USX` is syntactically valid), determine whether events are missing, ensure event time/impact is correct, or establish that the file is current. A header-only calendar is still allowed after explicit review and does not mean there are no real events. Review a reliable current source independently. These are snapshot reads, not a lock against changes after the final check.

### Recorded paper outcomes now require consistent sampled evidence

A completed paper trade stored the closing exit-side quote in `current_price`, but the history validator did not check that this quote supported the recorded outcome. A WIN now requires that quote to reach or cross the target; a LOSS requires the recorded exit to equal the sampled quote, while the existing stop-crossing and return checks still apply. The checks cover BUY and SELL and all records contributing to global totals, even if a damaged record is outside the currently selected page or filter.

No rows are repaired, deleted or reclassified. An inconsistent existing record makes history unavailable for review and can also prevent affected paper processing. Stop and preserve the database and logs for investigation; do not clear it to bypass the warning. Existing historical records from other implementations have not been exhaustively verified and may require separate review. No paper schema migration, outcome model change, fee simulation or broker execution is introduced. A valid paper record is not evidence of a real broker fill or tick-by-tick market path.

### Demo setup: calendar reference

A keyboard-accessible, collapsible **How to review the local news calendar** guide in the demo setup explains supported values, the native menu, the blocking window, and an illustrative CSV row. It is presentation-only: opening it does not read or change the calendar, check the review box, call the bridge, or place orders. It explicitly warns that missing events and plausible-looking typos cannot be detected. The existing account confirmation, limits, checkbox and Start/Cancel bridge are retained.

## Prioritized remaining limitations

- News completeness and trading suitability are a human responsibility; there is no automatic verified economic calendar. Freshness and missing events are not proven.
- The final news and journal checks are point-in-time checks, not filesystem locks against removal/replacement. Missing safety state across a fresh start cannot be distinguished from a new installation. Existing broker positions survive Stop and app shutdown.
- Paper outcomes sample completed scans rather than every market tick, exclude fees/swaps/liquidity, and use INCONCLUSIVE after a long quote gap. They are not profitability evidence.
- Native Windows, WebView2, MT5, actual account permissions, fills and protective orders have not been tested here. Follow `LOCAL_DEMO_ACCEPTANCE.md` with a separate demo account; no live-money or profitability guarantee is made.

## Upgrade and review

Stop the old application, verify MT5 orders/positions, and back up the complete stopped installation. Extract this ZIP to a separate writable folder. State is not automatically migrated; preserve the stopped, consistent paper database, execution journal and matching daily-risk anchors using `START_HERE.md` and `PAPER_AND_RECOVERY.md`. There is no schema migration in this round. Review **every** news-calendar row for the new accepted values before arming. If history becomes unavailable, retain the records and investigate rather than resetting anything.

See `support/round64/README.md` for reproducible synthetic checks and limitations.
