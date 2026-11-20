import unittest
from fib_fvg_research import backtest_fvg_timeframe
from test_fib_fvg_research import research_frame

class ResearchMetadataTests(unittest.TestCase):
    def test_counts_and_formulas_match_rows(self):
        report=backtest_fvg_timeframe(research_frame(),'H1',horizon=20,min_samples=1)
        rows=report['trades']; m=report['metrics']
        resolved=[r for r in rows if r['outcome'] in ('WIN','LOSS')]
        self.assertEqual(m['win_rate_denominator'],len(resolved))
        self.assertEqual(m['expectancy_denominator'],len(rows))
        self.assertEqual(m['no_touch_zones'],sum(r['outcome']=='NO_TOUCH' for r in rows))
        self.assertEqual(m['expired_zones'],sum(r['outcome']=='EXPIRED' for r in rows))
        self.assertEqual(m['win_rate_pct'],round(100*sum(r['outcome']=='WIN' for r in resolved)/len(resolved),1) if resolved else None)
        self.assertEqual(m['expectancy_r'],round(sum(r['r']/len(rows) for r in rows),3) if rows else None)
        self.assertIn('0R placeholders',report['metric_definitions']['expectancy_r'])
    def test_insufficient_data_has_definitions_without_invented_counts(self):
        report=backtest_fvg_timeframe(None,'H1')
        self.assertEqual(report['status'],'INSUFFICIENT_DATA')
        self.assertIn('metric_definitions',report)
        self.assertNotIn('metrics',report)
