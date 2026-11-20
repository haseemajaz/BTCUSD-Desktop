"""Reproducible offline sizing stress probe: python tests/sizing_stress.py."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import json
import random
from decimal import Decimal
from runtime_utils import calculate_position_size


def run(seed=3918, cases=2000):
    rng = random.Random(seed)
    accepted = 0
    for i in range(cases):
        balance = rng.uniform(100, 1000000)
        risk = rng.uniform(.01, 10)
        step = rng.choice([.01, .03, .1, .25, 1])
        maximum = rng.uniform(step, 100)
        distance = rng.uniform(.01, 100)
        value = rng.uniform(.01, 20)
        entry, stop = 1000, 1000-distance
        result, status = calculate_position_size(
            balance, risk, entry, stop, .01, value, step, maximum, step)
        if status == 200:
            accepted += 1
            lot = result['lot_size']
            assert Decimal(str(lot)) % Decimal(str(step)) == 0, (i, result)
            assert step <= lot <= maximum, (i, result)
            assert abs(entry-stop)/.01*value*lot <= balance*risk/100, (i, result)
    return {'seed': seed, 'cases': cases, 'accepted': accepted,
            'rejected': cases-accepted, 'invariant_failures': 0}


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
