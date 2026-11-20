# Optional No-Key Public Data — Resilient Mode

The scanner's primary operational feed remains the broker's MT5 `BTCUSDm`
symbol. Public feeds are optional, confirmation-only, and run in a background
thread. They cannot place orders and are never used for broker sizing.

## Included providers

- Coinbase BTC-USD spot
- Kraken XBT/USD spot
- Binance BTCUSDT spot and perpetual context
- Bybit BTCUSDT perpetual context
- OKX BTC-USDT-SWAP context
- Deribit BTC-PERPETUAL context
- Hyperliquid BTC perpetual context

## Failure behavior

- Each provider has its own state and retry schedule.
- Providers are polled concurrently, so a slow provider cannot delay another.
- Timeouts, DNS errors, HTTP 403/451/429, malformed replies, and regional blocks
  are contained inside that provider.
- Failed providers use exponential backoff with jitter and retry later.
- Stale cached values are labelled `STALE` and excluded from live medians.
- The scanner continues with MT5 when zero public providers are online.
- Initial or temporary MT5 outages are retried instead of closing the scanner.
- External price disagreement is recorded as context; it does not block signals.

## Local files

- `data/public_market_cache.json` — latest provider health and values.
- `data/public_market_history.jsonl` — five-minute aggregate observations used
  to build a 24-hour OI-change measure after enough history has accumulated.

## Commands

Run `CHECK_PUBLIC_DATA.bat` for a one-shot provider test.

Disable public feeds completely:

```bat
.venv\Scripts\python.exe scanner.py --no-public-data
```

Change the optional HTTP timeout:

```bat
.venv\Scripts\python.exe scanner.py --public-data-timeout 6
```

No API keys are requested or stored.
