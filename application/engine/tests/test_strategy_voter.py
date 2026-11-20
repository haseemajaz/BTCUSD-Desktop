import unittest
import math
from types import SimpleNamespace

from strategy_voter import vote


def p(side, ptype, confidence=80):
    return SimpleNamespace(
        signal=side, ptype=SimpleNamespace(value=ptype),
        confidence=confidence,
    )


class StrategyVoterTests(unittest.TestCase):
    def test_requires_independent_groups(self):
        result = vote({"M15": [p("BUY", "SMC"), p("BUY", "CHART")]}, min_groups=2)
        self.assertEqual(result.side, "WAIT")
        self.assertEqual(result.agreeing_groups, 1)

    def test_two_groups_confirm(self):
        result = vote({"M15": [p("BUY", "SMC"), p("BUY", "VOLUME")]}, min_groups=2)
        self.assertEqual(result.side, "BUY")
        self.assertEqual(result.agreeing_groups, 2)

    def test_invalid_vote_settings_and_scores_fail_closed(self):
        with self.assertRaises(ValueError):
            vote({}, min_groups=0)
        result = vote({
            "M15": [p("BUY", "SMC", math.nan), p("BUY", "VOLUME", 80)]
        }, min_groups=2)
        self.assertEqual(result.side, "WAIT")
        self.assertEqual(result.agreeing_groups, 1)


if __name__ == "__main__":
    unittest.main()