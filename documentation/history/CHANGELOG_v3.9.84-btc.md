# v3.9.84-btc

- Share strict bounded saved-packet reads and the existing age/explicit-readiness gate across console viewers.
- Identify each eligible section as saved, not verified live scanner/broker readiness, with its own timestamp/age.
- Validate displayed known metrics and shapes without text/boolean coercion or invented zeros.
- Build complete output before printing; report expected failures cleanly and exit nonzero.
- Resolve radar inputs relative to installation, not process working directory; retain independent radar/matrix provenance.
- Anchor radar batch launcher and preserve Python exit status in both Windows viewers.
- Make viewer imports safe. Add 36 tests and real CLI/valid-output probes without modifying any prior tests or trading/risk/producer/frontend logic.
- Native Windows/MT5 demo/shadow acceptance remains required before enhancements.
