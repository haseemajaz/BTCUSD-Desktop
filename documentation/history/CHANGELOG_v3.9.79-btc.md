# v3.9.79-btc

## v3.9.79 — Optional evidence and dashboard recovery

Rejects invalid known simulation/regime metadata; simulation notes preserve recorded methods/limitations instead of mislabeling legacy models. Recorded ADX is independent of confidence adjustment, including genuine zeros. Dashboard refresh clears absent optional panels and stale timestamps, bounds stored-analytics reads, and handles asynchronous chart failures.

**Checks:** 2,342 tests (22 new methods), 163 actual-page browser scenarios; no final failures/errors/skips/captured warnings. One helper-only isolated fixture update; all existing assertions/test-method ASTs are unchanged. Calculations, server function ASTs and risk controls are unchanged. See `V3.9.79_OPTIONAL_EVIDENCE_AUDIT.md`.

Native Windows/MT5 demo acceptance remains required before enhancements. Timeouts do not cancel server work or add mutation retries. Back up, stop processes and extract the full ZIP separately. No runtime-data migration or global bug-free certification.

