# v3.9.27-btc — Calibration and research-worker integrity

- Validate complete calibration bins/configuration before prediction/evaluation/save and after load.
- Reject boolean/string bin numerics and incoherent bounds/counts/probabilities; preserve valid files on failed save.
- Require bool/integer 0/1 outcome labels; reject float equality lookalikes and invalid configuration refits.
- Reject duplicate normalized confidence candidates; correct all-winning PF tie-break without serializing infinity.
- Reject opposite nonzero cash/R signs, blank exit reasons and nonfinite PF ratios in summaries.
- Use a fresh worker bid/ask quote rather than cached web spread or implicit 0.30 fallback.
- Retain genuine zero spread and record sampled quote time/symbol as constant-proxy provenance.
- Release worker feed on failed/raising connection and refuse quote-failed publication.
- Add 36 tests; 682 pass with no skips on Linux.

No new detector/entry model or automatic execution. Calibration structure is not forecasting proof; sampled spread is not historical fills. Stop writers/back up models/state/results before upgrade. See audit report for compatibility and deployment gates.
