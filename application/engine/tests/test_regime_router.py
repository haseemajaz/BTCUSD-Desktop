import unittest
from types import SimpleNamespace

from regime_router import RegimeRouter


def pattern(ptype, name="Pattern", grade="A"):
    return SimpleNamespace(
        ptype=SimpleNamespace(value=ptype),
        name=name,
        _grade=grade,
    )


class RegimeRouterTests(unittest.TestCase):
    def setUp(self):
        self.router = RegimeRouter()

    def test_range_blocks_breakout(self):
        result = self.router.evaluate(
            pattern("CHART", "Range Breakout"),
            {"name": "RANGING"},
        )
        self.assertFalse(result.allowed)

    def test_volatile_requires_grade_a(self):
        result = self.router.evaluate(
            pattern("SMC", grade="B"),
            {"name": "VOLATILE"},
        )
        self.assertFalse(result.allowed)

    def test_trend_allows_smc(self):
        result = self.router.evaluate(
            pattern("SMC"),
            {"name": "TRENDING_UP"},
        )
        self.assertTrue(result.allowed)


if __name__ == "__main__":
    unittest.main()