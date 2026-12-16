# BTCUSD Desktop

[![CI](https://github.com/haseemajaz/BTCUSD-Desktop/actions/workflows/ci.yml/badge.svg)](https://github.com/haseemajaz/BTCUSD-Desktop/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/haseemajaz/BTCUSD-Desktop?include_prereleases&sort=semver)](https://github.com/haseemajaz/BTCUSD-Desktop/releases/latest)
[![Licence: Apache-2.0](https://img.shields.io/badge/licence-Apache--2.0-blue.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](pyproject.toml)

A Windows desktop research and paper-trading terminal for BTCUSD on
MetaTrader 5: live multi-timeframe analysis, a paper-trading workspace,
an opportunity radar, a chart studio, strategy research/backtesting —
and an opt-in, guarded **DEMO-only** auto-trader. Real and contest
accounts are blocked; the app always starts **DISARMED**.

![BTCUSD Desktop preview illustration](documentation/dashboard-preview.png)

*Generated illustration in the app palette — not a screenshot. A real
capture will replace it after the Windows native acceptance pass.*

**Current version:** engine v3.9.102-btc (single source of truth:
`application/engine/_version.py`), package Round 108.

## Run it

Read **`documentation/START_HERE.md`** first. Short version: extract to a
new writable local folder, double-click **`RUN_BTCUSD.bat`**. You need
64-bit Windows, Python 3.12 (with the `py` launcher), the Edge
WebView2 Runtime, and MT5 installed, running and signed in. First run
asks permission, creates a private `.runtime/venv`, and installs the
pinned dependencies from PyPI — no global installs, no EXE.

## Layout

```text
RUN_BTCUSD.bat            daily launcher (the only top-level program file)
README.md  LICENSE  THIRD-PARTY-NOTICES.md  pyproject.toml
application/
  bootstrap.py            first-run environment + preflight
  desktop_app.py          WebView2 window, native menus, lifecycle
  desktop_host.py         private loopback host (random port, secret cookie)
  auto_trader.py          guarded DEMO execution
  trade_setup.html        risk/lot confirmation popup
  requirements-desktop.txt  pinned desktop dependencies
  engine/                 analysis engine, HTML views, tests
    _version.py           THE version — import it, never re-type it
    shared.css            THE design tokens — see scripts/sync_design_tokens.py
    server.py             Flask app (42 routes) + scanner/paper workers
    tests/                unittest suite + Playwright browser checks
documentation/            START_HERE, audits, release notes, history
scripts/
  build_release.py        stamp version, rebuild manifests, verify, zip
  sync_design_tokens.py   push shared.css tokens into every HTML view
.github/workflows/ci.yml  Linux + Windows test jobs
```

## Develop

```bat
py -m pip install -r requirements-dev.txt
py -m unittest discover -s application\engine\tests -p "test_*.py"
```

Dependencies are pinned (`==`) in `application/engine/requirements.txt`
and `application/requirements-desktop.txt`. Bump them deliberately, in
one commit, after the full suite passes.

## Safety, honestly

Paper trading is a local simulation (fees/swaps/liquidity not simulated).
Demo execution is opt-in per session, capped, journalled, and blocked on
real/contest accounts — but it is **not certified**: complete
`documentation/LOCAL_DEMO_ACCEPTANCE.md` on your own machine before
relying on even demo execution. Nothing here is financial advice, and no
profitability claim is made anywhere in this package.

## Licence

Apache License 2.0 — see `LICENSE`. Third-party components keep their
own licences — see `THIRD-PARTY-NOTICES.md`.
