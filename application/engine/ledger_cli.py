"""Inspect the built-in candle and paper-trade ledger."""

import argparse
import json
from trade_ledger import TradeLedger
from runtime_utils import strict_json_loads


def _row_limit(raw):
    try:
        value = int(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise argparse.ArgumentTypeError("limit must be an integer from 1 to 1000") from exc
    if not 1 <= value <= 1000:
        raise argparse.ArgumentTypeError("limit must be an integer from 1 to 1000")
    return value


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["summary", "open", "recent-candles", "matches"])
    p.add_argument("--db", default="data/super_agent.db")
    p.add_argument("--limit", type=_row_limit, default=20,
                   help="maximum rows for recent-candles and matches (1-1000)")
    args = p.parse_args()
    ledger = TradeLedger(args.db)
    try:
        if args.command == "summary":
            result = ledger.summary()
        elif args.command == "open":
            result = [dict(x) for x in ledger.open_trades()]
        elif args.command == "recent-candles":
            result = [dict(x) for x in ledger.db.execute(
                "SELECT * FROM candles ORDER BY id DESC LIMIT ?", (args.limit,)
            )]
        else:
            result = [dict(x) for x in ledger.db.execute("""
              SELECT c.symbol,c.timeframe,c.open_time,l.logic_name,l.score,l.reason
              FROM candle_logic l JOIN candles c ON c.id=l.candle_id
              WHERE l.matched=1 ORDER BY c.id DESC LIMIT ?
            """, (args.limit,))]
        # Validate before printing: no Infinity/NaN, duplicate encoded keys or
        # integers outside the shared finite-number reader contract.
        encoded = json.dumps(result, indent=2, default=str, allow_nan=False)
        strict_json_loads(encoded, require_object=False)
    except BaseException as primary:
        try:
            ledger.close()
        except BaseException as cleanup:
            try:
                primary.add_note("Ledger CLI cleanup failed: " + type(cleanup).__name__)
            except BaseException:
                pass
        raise
    else:
        # Close before output. A broken stdout cannot leak the connection, and
        # a close failure cannot leave an apparently successful JSON payload.
        ledger.close()
    print(encoded)


if __name__ == "__main__":
    main()
