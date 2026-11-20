# v3.9.70-btc

- Scope cooperating MT5 symbol-read permission to shared initialization generation, including failed attempts.
- Revalidate peers after reinitialization without changing lease ownership or explicit symbol identity.
- Require literal successful history-retry reselection; clear readiness before exceptions/interruption.
- Add 20 regression methods; maintain one current-generation readiness fixture.
- 2,158 tests, 100 threaded fake-native cycles, 200 ordinary snapshot comparisons. Native Windows/broker recovery remains unverified.

See V3.9.70_MT5_GENERATION_AUDIT.md for evidence, upgrade precautions and limits.
