# v0.3 — Multi-timeframe accuracy and reliability

## Added

- `mtf_engine.py`: point-in-time timeframe alignment using candle close times
- `data_manager.py`: data validation, immutable CSV snapshots, and SHA-256
  manifests
- `news_gate.py`: deterministic pre/post-event trading lock
- `regime_router.py`: strategy-family routing by market regime
- multi-frame and news options in `research_backtest.py`
- live scanner news blocking and regime-routing audit context
- closed-candle-only MT5 retrieval by default
- eight additional unit tests

## Safety behavior

- A bar timestamp is treated as its opening time.
- An H1 bar opening at 10:00 cannot be used before 11:00.
- A currently-forming MT5 bar is excluded from normal scanner decisions.
- Missing calendar data never pretends the market is news-safe; the README
  explicitly warns that an empty calendar means no news protection.
- News and regime decisions are written to the audit trail.

## Still intentionally excluded

- automatic live order execution
- LLM-generated entries, stops, targets, or sizing
- automatic strategy promotion
- claims of profitability from synthetic or retrospective smoke tests