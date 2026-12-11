## What changed

## Why

## Verification
- [ ] Full unit suite: `python -m unittest discover -s tests -p "test_*.py"` (count: ___)
- [ ] `ruff check --select E9,F,B904,B905,B007 application/ scripts/`
- [ ] `python scripts/sync_design_tokens.py --check`
- [ ] `python scripts/check_js_syntax.py`
- [ ] Coverage floors (if core modules touched)

## Not run / not verified
<!-- e.g. Windows/WebView2/MT5 native acceptance, Playwright -->

## Safety
- [ ] DEMO-only boundary and starts-DISARMED default unchanged
- [ ] No credentials, account state, databases, or webhook URLs committed
