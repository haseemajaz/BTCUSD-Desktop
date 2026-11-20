"""Read-only Windows/MT5 history diagnostics. No trade or state mutation."""
import argparse
import json
from pathlib import Path
from runtime_utils import atomic_json_write
from live_history import collect_live_histories, history_signal_gate
from data_manager import TIMEFRAME_MINUTES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--symbol', default='BTCUSD')
    parser.add_argument('--output', default='data/mt5_history_diagnostics.json')
    args = parser.parse_args()
    try:
        from mt5_feed import MT5Feed
    except ImportError:
        parser.exit(2, 'Run with the Windows project .venv containing MetaTrader5.\n')
    feed = MT5Feed(args.symbol)
    try:
        if not feed.connect():
            parser.exit(2, 'Cannot connect to MT5; open the terminal and retry.\n')
        frames, reports = collect_live_histories(feed, list(TIMEFRAME_MINUTES))
        payload = {'symbol': feed.symbol, 'mode': 'read_only_history_diagnostics',
                   'timeframes_ready': list(frames), 'history_quality': reports,
                   'signal_gate': history_signal_gate(reports),
                   'note': 'Gaps are observed timestamp discontinuities; their broker cause is not inferred.'}
        atomic_json_write(args.output, payload)
        print(json.dumps(payload, indent=2, allow_nan=False))
        print(f'Diagnostics saved to {args.output}. Review/redact account identifiers in console logs before sharing.')
    finally:
        feed.disconnect()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
