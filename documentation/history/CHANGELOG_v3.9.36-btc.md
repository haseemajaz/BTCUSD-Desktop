# v3.9.36-btc

## v3.9.36 — Standalone web-worker ownership audit

The standalone web entry point now owns scanner, periodic export and asynchronous backtest thread handles. Importing `server.py` no longer launches an export thread (database schema initialization remains). The scanner releases its feed in owner cleanup, including setup failure and interruption, and blocks stale live publication on exit. Detector exceptions block the affected cycle instead of becoming empty evidence.

Cooperative stop interrupts waits, blocks new authenticated mutations/backtest launches and readiness, and checks stop before starting final result/snapshot publication. Shutdown joins outside the ownership lock with one bounded monotonic budget, diagnoses timeouts/partial startup/worker failures and prevents restart while old workers remain. SIGINT/SIGTERM unwind the main standalone owner; prior handlers are restored. Periodic export errors are recorded and retried at the next hourly interval, not swallowed or allowed to silently terminate the loop.

**Checks:** 1,111 tests passed, no skips; 42 new methods. Real Linux SIGINT/SIGTERM tested with the actual server owner and worker manager, controlled app runner and a real SQLite transaction. Source and fresh extraction reran the full suite. Execution stress: 600 paired runs / 1,413 matched trade pairs, zero invariant failures. Sizing: 2,000 cases, zero invariant failures. See `V3.9.36_WEB_WORKER_AUDIT.md` and `BUILD_VALIDATION.md`.

**Launchers:** `START.bat` and `START_BTCUSD_PLATFORM.bat` run the web server; `START_SCANNER.bat` runs the separate console scanner and `START_ALWAYS_ON.bat` supervises that console process. This clarifies previous broad launcher wording; they are not interchangeable web paths.

**Upgrade:** stop writers and back up runtime data before replacing application files; keep your existing environment/configuration/data separately. Test the web and console launchers on Windows/MT5 demo. Stop is cooperative, not native-call cancellation or an atomic stop/write barrier; already active work may finish. A timeout is diagnosed, not force-killed. Production WSGI ownership, active HTTP-request draining, native Windows/MT5, broker fills/costs and holdout/demo remain unverified. No new strategy, automatic execution, schema migration or regenerated DOCX.

