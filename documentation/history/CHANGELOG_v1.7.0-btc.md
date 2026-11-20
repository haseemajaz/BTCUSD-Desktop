# BTCUSD Super Agent Research v1.7.0-btc

## Added

- Latest-qualified alternating-pivot swing selection with fallback disclosure.
- Fibonacci 65% golden pocket and 1.272/1.618/2.0 extensions.
- Premium, discount, equilibrium, and ATR-normalized swing context.
- FVG freshness, age, size/ATR, consequent encroachment, mitigation,
  displacement, formation-volume ratio, and quality score.
- Inverse-FVG detection after a completed close through the gap.
- Balanced price ranges from opposing active FVG overlap.
- Multi-timeframe OTE/FVG/IFVG clusters with direction, conflict, and score.
- Timeframe setup-quality ranking and packet-level FIB/FVG summary.
- Inverse-FVG and multi-timeframe cluster radar candidates.
- Expanded AI prompt coverage for extensions, IFVG, BPR, freshness, and clusters.

## Safety

- Quality and cluster scores are rankings, not win probabilities.
- Mixed-direction clusters are not promoted as directional radar setups.
- All inversion decisions require completed closes.
- No automatic live-order execution was added.