"""Run point-in-time FVG research on a broker-exported OHLCV CSV."""
import argparse
from pathlib import Path
import json
import pandas as pd

from fib_fvg_research import backtest_fvg_timeframe
from data_manager import read_ohlc_csv
from runtime_utils import atomic_json_write, resolve_project_path, ensure_distinct_output


def main():
    parser=argparse.ArgumentParser(description="BTCUSD FIB/FVG point-in-time research")
    parser.add_argument("csv",help="Broker OHLCV CSV")
    parser.add_argument("--timeframe",default="H1")
    parser.add_argument("--horizon",type=int,default=30)
    parser.add_argument("--min-samples",type=int,default=30)
    parser.add_argument("--output",default="data/fib_fvg_research_cli.json")
    args=parser.parse_args()
    source=resolve_project_path(args.csv)
    path=ensure_distinct_output(args.output,source)
    df=read_ohlc_csv(source)
    report=backtest_fvg_timeframe(df,args.timeframe,args.horizon,args.min_samples)
    ensure_distinct_output(path,source)
    atomic_json_write(path,report)
    print(f"Saved {path}")
    print(json.dumps(report.get("metrics") or {},indent=2))
    print(f"Status: {report.get('status')} | sample={report.get('sample_size')}")


if __name__=="__main__":
    main()