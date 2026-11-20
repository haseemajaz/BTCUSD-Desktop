# Complete merged package · Round 50

This complete source-based Windows package builds on the merged Round 49 package. Prior improvements, documents and evidence remain included. The underlying engine remains v3.9.102-btc, not a reconstructed v3.9.103 release. No patch installation is required.

## Chart-scale correction and review

The chart's old price bounds used candle lows/highs and selected paper stop/target values, but not the plotted exit price. An eligible exit beyond those bounds could be drawn outside the plot even though marker inspection described it as plotted. The scale now also includes selected entry and any eligible plotted exit price, so it includes the same prices that the canvas plots. An exit outside the displayed candle timestamps or without a finite price is not included. The existing nearest-timestamp mapping is unchanged. The price scale can become wider when an extreme marker is included; this is deliberate and may make candles appear flat.

An initially collapsed **Inspect chart price scale** disclosure compares displayed candle extrema with the padded chart scale, identifies the inputs, and explains the padding and limitations. When candle range is less than 10% of the padded scale, its visible heading flags compression. This is a geometric display observation, not an assessment of market volatility. Values are rounded for presentation; padding can extend the axis below zero without representing an observed price. The scale alone cannot establish freshness or verify saved records. Paper markers and outcomes remain simulations, not broker orders, fills, account P&L or trade signals.

The app change is confined to `application/engine/workspace.html`: no backend, trading, paper monitoring, alert, risk or safety code was changed. Opening the disclosure causes no extra network request. Earlier features are retained.

## Upgrade and prerequisites

Stop the old app and back up the complete installation, paper history, execution/safety journals and other state. Extract this ZIP to a new writable local folder; existing state is **not automatically migrated**. Follow `START_HERE.md` and `PAPER_AND_RECOVERY.md`; do not delete or reset journals to bypass safeguards. Run `RUN_BTCUSD.bat` on Windows. Python 3.11/3.12, WebView2 and MT5 are external prerequisites; first-time setup downloads dependencies. This is not a standalone offline EXE.

## Validation and limits

347 focused synthetic browser checks covered 12 widths, keyboard focus, compression, zero-range fallback, marker eligibility and chart bounds. A direct comparison reproduces the old off-plot exit and checks the corrected position. Fifteen ordinary synthetic chart canvases matched the exact Round 49 baseline pixel-for-pixel. Earlier workspace and browser suites and 2,942 Python tests passed. Synthetic results and previews are in `support/round50`. These checks do not prove live-market behavior, performance or profitability. Windows, WebView2 and actual MT5 integration were not tested here; complete the native acceptance checklist before relying on even demo execution.
