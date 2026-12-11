# Contributing to BTCUSD Desktop

Thanks for your interest. This is a research and paper-trading
terminal with a guarded DEMO-only auto-trader; contributions are
welcome within the safety boundaries below.

## Safety boundaries (non-negotiable)

- Auto-trading stays **DEMO-only**. REAL and CONTEST accounts remain
  blocked, and the app always starts **DISARMED**.
- Do not weaken the freshness, publication, or eligibility gates, and
  do not add an execution path that bypasses them.
- Never commit credentials, account state, databases, journals, or
  `.env` files. Webhook URLs can carry tokens in the path — treat
  them as secrets and never log them.
- Simulated/paper results are in R, not money, and are never
  presented as profitability evidence.

## Development setup

- **Python 3.12 only** (64-bit). The pinned numpy/scipy have no
  CPython 3.11 wheels; `pyproject.toml` enforces `>=3.12,<3.13`.
- The app runs on Windows (WebView2 + MT5), but the engine test
  suite runs anywhere:

  ```bash
  python -m venv .venv && . .venv/bin/activate
  grep -v -E "^(MetaTrader5|win10toast)" application/engine/requirements.txt > /tmp/req.txt
  pip install -r /tmp/req.txt
  cd application/engine
  python -m unittest discover -s tests -p "test_*.py"
  ```

## Gates (CI runs all of these on Linux and Windows)

```bash
python scripts/sync_design_tokens.py --check   # design-token sync
python scripts/check_js_syntax.py              # inline JS parses
ruff check --select E9,F,B904,B905,B007 application/ scripts/
python scripts/check_coverage_floors.py <coverage.json>
```

- Design tokens live in `application/engine/shared.css`; edit there,
  then run `scripts/sync_design_tokens.py`. No new hex colour
  literals in views — guards enforce this.
- New behaviour needs tests in `application/engine/tests/`
  (`test_roundNN_*.py` for round work). Timestamps in tests are
  built per test, never anchored at import time.
- `scanner.py` cannot be imported without MetaTrader5; its tests
  drive the class by AST extraction (see `test_round80_scanner.py`).

## Pull requests

Keep changes scoped, describe what you verified (test counts, gates
run), and state plainly what you did not run (e.g. Windows/WebView2/
MT5 native acceptance). By contributing you agree your work is
licensed under Apache-2.0, the project licence.
