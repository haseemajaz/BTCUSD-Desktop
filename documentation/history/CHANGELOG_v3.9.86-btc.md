# v3.9.86-btc

## v3.9.86 — Desktop snapshot ownership and rejected updates

Owns mutable update packets and renderer frames, detaches historical events from current Patterns, and prepares complete state before committing. Structural/copy/ranking failures publish unavailable state for the next GUI refresh rather than partly replacing state or escaping as ordinary input errors. Existing ranking/history dedup/capacity and all trading gates are unchanged.

**Checks:** 2,574 tests (40 new headless ownership/commit regressions), 299 retained browser scenarios. All 137 previous test/support files unchanged. Widget doubles are not native Tk certification. See `V3.9.86_DESKTOP_OWNERSHIP_AUDIT.md`. Native Windows/Tk/MT5/BTCUSDm demo/shadow acceptance is required before enhancements. Earlier sections below are historical.

See the audit for method, reproduced defects, preserved boundaries, acceptance and rollback.
