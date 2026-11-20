# v3.9.22-btc — Live freshness and state integrity

- Extend contiguous warm-up/freshness isolation to standalone base/confirmation histories.
- Reject stale/future nominal candle closes; evaluate live sources at one post-read instant.
- Preserve existing paper monitoring while history waits; expose data degradation in health.
- Route missing/stale web quotes through recovery and separate validation faults from reconnect errors.
- Gate web live readiness using completed phases, monotonic heartbeat, and individual packet generation metadata.
- Label periodic research as historical; block stale state/chart/packet/AI-export readiness.
- Recheck publication quotes, entry windows, news, and votes after downstream latency.
- Retain source precision in signal, quote, chart, and AI candle transport.
- Fingerprint full frames to refresh revised middle-row chart data; reset research cache on same-latest-bar revisions.
- Use strict bounded JSON for FVG/risk/export reads; preserve corrupt FVG state rather than reset it.
- Reject boolean risk anchors; distinguish sub-cent zone IDs while preserving cent-aligned identities.
- 487 tests passed with no skips; 62 new regression methods.

No trading enhancements, automatic orders, native Windows certification, atomic multi-file/cross-producer protocol, automatic state migration, profitability claim, or DOCX regeneration. See V3.9.22_LIVE_FRESHNESS_STATE_AUDIT.md before upgrading.
