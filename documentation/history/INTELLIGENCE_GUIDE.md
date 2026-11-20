# Bitcoin Decision Intelligence Engine — v1.4

The intelligence layer synthesizes evidence; it does not replace the existing
signal, voting, lifecycle, news, drift, spread, sizing, or portfolio gates.

## Five component scores

- **Technical (38%)** — weighted M1/M5/M15/H1/H4 EMA separation, 5/20-bar
  returns, ATR, volatility percentile, and volume anomaly. Higher timeframes
  receive more weight.
- **Filtered pattern breadth (27%)** — confidence-weighted BUY versus SELL
  evidence after existing filters and regime routing.
- **Derivatives (20%)** — median funding, perpetual basis, 24-hour OI change
  after local history exists, and price/OI combinations.
- **Microstructure (15%)** — median top-book quote imbalance and available
  taker buy/sell ratio.
- **Options (10% when available)** — verified 30-day ATM IV, IV rank,
  put/call open-interest ratio, 25-delta skew, front-expiry concentration, and
  max pain. When this optional layer is available, the original four weights
  are proportionally reduced to 90% of the composite. When absent, the original
  four-layer weights remain unchanged.

The bounded composite determines `BULLISH`, `BEARISH`, or `NEUTRAL`. Confidence
also considers source breadth and spot/perpetual diversity; it is not a win
probability.

## Decision layer

- **Agreement score** measures directional agreement among active evidence
  layers. It is not a win probability.
- **Market regime** labels trend advance/decline, compression, volatility
  expansion, transition, or data-limited conditions.
- **Decision state** is `SELECTIVE_LONG`, `SELECTIVE_SHORT`, `WAIT`, or
  `RISK_OFF`.
- **Advisory risk multiplier** is 0.25x, 0.50x, 0.75x, or 1.00x based on risk,
  evidence conflict, data breadth, and confidence. It never modifies the
  existing broker-native risk calculation automatically.
- **Scenario plan** always includes primary, alternate, and tail-risk cases
  with conditions and invalidation.
- **Layer quality** and `missing_inputs` make partial analysis explicit.

## Optional options context

Copy `data/options_context.example.csv` to `data/options_context.csv` and update
it only from a verified, timestamped source. The scanner rejects rows newer than
the decision time and rows older than the configured freshness limit (36 hours
by default). Missing data disables this layer without blocking MT5 analysis.

`skew_25d_pct` is put IV minus call IV. Positive values indicate richer downside
protection; negative values indicate richer upside calls. Options states are
`DOWNSIDE_HEDGING`, `CALL_SPECULATION`, `HIGH_VOL_EVENT`,
`OPTIONS_BALANCED`, or `UNAVAILABLE`.

## Psychology states

- `LEVERAGED_FOMO` — strong positive price, OI, and funding expansion.
- `LEVERAGED_PANIC` — strong negative price with OI expansion and negative
  funding.
- `SHORT_COVERING` — price up while OI contracts.
- `LONG_LIQUIDATION` — price down while OI contracts.
- `SPOT_LED_ACCUMULATION` — spot leads perpetuals during positive technical
  structure.
- `PERP_LED_SPECULATION` — perpetual premium expands during a bullish move.
- `BALANCED` — no high-conviction psychology state.

## Risk states

- `NORMAL` — no major structural warning.
- `ELEVATED` — crowding, partial data, divergence, or other caution.
- `HIGH` — leveraged euphoria/panic, liquidation conditions, extreme ATR, or
  excessive cross-venue dispersion.

High risk does not predict direction. It means execution and tail risk are
worse, so the posture becomes defensive.

## Outputs

- Desktop intelligence strip in full dashboard mode.
- Console summary every configured status interval.
- `data/latest_intelligence.json` full machine-readable packet.
- Audit event `bitcoin_intelligence`.
- Signal decision context contains the exact packet used at decision time.
- `VIEW_ANALYSIS.bat` shows reasons, warnings, invalidation, and timeframe data.
- `GET /api/intelligence` exposes the latest packet to the local web server.

## Interpretation boundary

Confidence is evidence quality and agreement—not a guaranteed probability of
profit. Order-book imbalance can be cancelled or spoofed, venue data is partial,
and OI units are normalized only where the provider supplies adequate contract
information. Validate every model with point-in-time data and realistic costs.
