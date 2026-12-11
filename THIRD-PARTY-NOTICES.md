# Third-party notices

BTCUSD Desktop (Apache-2.0, Copyright 2026 Haseem Ajaz; see `LICENSE`) uses and/or bundles the
following third-party components. Their licences remain in force for
those components. Versions are the pins from
`application/engine/requirements.txt` and
`application/requirements-desktop.txt` (Round 76). The release builder
verifies this table against the pins and fails the build on drift.

| Component | Version (pinned) | Licence | How it is used |
|---|---|---|---|
| Chart.js | 4.4.1 (bundled, `application/engine/vendor/chart-4.4.1.umd.js`) | MIT | Research charts. Full licence text: `application/engine/vendor/CHARTJS-LICENSE.txt` |
| Flask | 3.1.3 | BSD-3-Clause | Local loopback HTTP service |
| flask-cors | 6.0.5 | MIT | Optional CORS for the standalone server (off unless configured) |
| pandas | 3.1.2 | BSD-3-Clause | Market-data frames and analysis |
| NumPy | 2.5.5 | BSD-3-Clause (plus bundled-library notices in the wheel) | Numerical analysis |
| SciPy | 1.18.1 | BSD-3-Clause (plus bundled-library notices in the wheel) | Statistics / research calculations |
| pywebview | 5.4 | BSD-3-Clause | Native WebView2 application window |
| MetaTrader5 (Python package) | 5.0.4424 | MetaQuotes Ltd terms (proprietary) | Bridge to the MetaTrader 5 terminal; the terminal itself is separate MetaQuotes software |
| win10toast | 0.9 (Windows only) | MIT | Desktop toast notifications |
| Microsoft Edge WebView2 Runtime | system component | Microsoft terms | Renderer for the app window; installed separately, not bundled |

Development-only tools (not shipped to end users): Playwright (Apache-2.0),
pip-audit (Apache-2.0), ruff (MIT) — see `requirements-dev.txt`.

This inventory was compiled in Round 74 from the pinned requirements and
is verified against them by `scripts/build_release.py` since Round 76.
If a dependency is added or replaced, update this file in the same commit.
