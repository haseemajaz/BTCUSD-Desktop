import unittest
from event_backtester import summarize
from test_v3_9_27_calibration_research import trade

class CurveMetadataTests(unittest.TestCase):
    def test_empty_report_is_explicit_and_complete(self):
        d=summarize([],bootstrap_samples=1)
        self.assertEqual(d['equity_curve_total_points'],0)
        self.assertFalse(d['equity_curve_truncated'])
        self.assertEqual(d['trade_records_total'],0)
        self.assertFalse(d['trade_records_truncated'])
    def test_limits_are_disclosed_without_changing_return(self):
        d=summarize([trade(1.0) for _ in range(201)],bootstrap_samples=1)
        self.assertEqual((d['total_trades'],d['total_r']),(201,201))
        self.assertEqual((len(d['equity_curve']),d['equity_curve_total_points'],d['equity_curve_truncated']),(200,201,True))
        self.assertEqual((len(d['trade_records']),d['trade_records_total'],d['trade_records_truncated']),(100,201,True))
        self.assertEqual(d['equity_curve'][0]['bar'],2)
