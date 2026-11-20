# v3.9.65-btc

- Shared strict JSON reads distinguish true open-time absence from post-open IO failure.
- Post-open FileNotFoundError is surfaced as JsonSnapshotIOError with the original cause, preventing false daily-risk initialization and empty FVG defaults.
- Primary read failures/interruption survive secondary close and diagnostic faults; owned handles close best effort.
- Strict JSON validation, valid values and default risk/strategy settings remain unchanged.
- 24 new methods; 2,022 tests pass with zero skips/ResourceWarnings. See V3.9.65_JSON_READ_AUDIT.md for evidence and unverified native Windows/MT5 limits.
