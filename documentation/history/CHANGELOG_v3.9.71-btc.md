# v3.9.71-btc

- Add observed native feed identity tokens (initialization generation, symbol revision, contract).
- Discard whole history batches on detected identity drift; preserve stable per-timeframe faults.
- Guard live/research loading, publication, sizing and final paper-admission boundaries.
- Include identity in chart/research cache keys to avoid old contract labels and retained research across changes.
- Add 26 regression methods and an optional controlled-cycle test-fixture feed hook.
- 2,184 tests, 100 threaded mocked peer-reinitialization cycles, 200 stable batch comparisons.

Observed boundary checks are not atomic broker snapshots, cross-process isolation or rollback. Native Windows/BTCUSDm recovery remains unverified. See V3.9.71_FEED_IDENTITY_AUDIT.md.
