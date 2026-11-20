import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import server
from event_backtester import summarize
from report_validation import validate_report_metrics, event_report_consistency
from trade_radar import _candidate
from test_v3_9_27_calibration_research import trade


def report(values=(2, -1, 0)):
    result = summarize([trade(value) for value in values], bootstrap_samples=1)
    result['engine'] = {'name': 'chronological_event_backtester'}
    return result

class EventIntegrityTests(unittest.TestCase):
    def test_valid_and_truncated_and_empty_reports(self):
        for values in ((), (2, -1, 0), (1,)*201, (0.3333333333, -0.1111111111)):
            result = report(values)
            before = copy.deepcopy(result)
            self.assertIs(validate_report_metrics(result), result)
            self.assertEqual(before, result)
            self.assertEqual(event_report_consistency(result), {'summary': 'checked', 'curve': 'checked'})

    def test_known_model_contradictions_fail_closed(self):
        for field, value in [('wins',0), ('expired',1), ('win_rate',99), ('expectancy',2), ('total_r',3), ('equity_curve_total_points',5), ('equity_curve_truncated',True)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_report_metrics({**report(), field:value})
        result=report();result['equity_curve'][-1]['cum_r']=-5
        with self.assertRaises(ValueError):validate_report_metrics(result)

    def test_zero_report_cannot_have_nonzero_r(self):
        result=report(());result['total_r']=1
        with self.assertRaises(ValueError):validate_report_metrics(result)

    def test_legacy_or_incomplete_does_not_invent_checks(self):
        result=report();del result['engine']
        result['win_rate']=1
        validate_report_metrics(result)
        self.assertEqual(event_report_consistency(result)['summary'],'not_checked')
        result=report();del result['breakeven']
        self.assertEqual(event_report_consistency(result)['summary'],'not_checked')
        result=report();del result['equity_curve_total_points']
        self.assertEqual(event_report_consistency(result),{'summary':'checked','curve':'not_checked'})

    def test_rounding_tolerance(self):
        result=report((1,0,0));result['win_rate']=33.333;result['expectancy']=0.333333
        self.assertEqual(event_report_consistency(result)['summary'],'checked')

class EventIntegrityAPITests(unittest.TestCase):
    def setUp(self):
        self.saved=copy.deepcopy(server.bt_state);self.token=server.api_token
        self.addCleanup(self.restore);server.api_token='';server.bt_state.update(running=False,step='idle',error='',results=None)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'results.json';self.patcher=patch.object(server,'RESULTS_FILE',self.path);self.patcher.start();self.addCleanup(self.patcher.stop)
    def restore(self):
        server.bt_state.clear();server.bt_state.update(self.saved);server.api_token=self.token
    def request(self):
        with server.app.test_client() as c:return c.get('/api/backtest/results')
    def test_contradiction_503_current_and_saved(self):
        bad={**report(),'win_rate':99}
        for is_current in (True,False):
            with self.subTest(current=is_current):
                server.bt_state['results']=bad if is_current else None
                self.path.write_text(json.dumps(bad, default=str))
                response=self.request()
                self.assertEqual(response.status_code,503)
                self.assertFalse(response.get_json()['ready'])
                self.assertNotIn('total_r',response.get_json())
    def test_status_derived_not_trusted_from_storage(self):
        result=report();result['summary_consistency']={'summary':'unchecked malicious'}
        server.bt_state['results']=result
        response=self.request()
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.get_json()['summary_consistency'],{'summary':'checked','curve':'checked'})
        self.assertEqual(result['summary_consistency']['summary'],'unchecked malicious')

class RadarRoundingTests(unittest.TestCase):
    def candidate(self, side, trigger, stop, target):
        return _candidate('M15','TEST',side,70,trigger,stop,target,100,{},[],[])
    def test_rounding_collapse_is_suppressed_for_both_directions(self):
        self.assertIsNone(self.candidate('BUY',100.004,100.001,100.006))
        self.assertIsNone(self.candidate('SELL',100.004,100.006,100.001))
    def test_coherent_published_levels_retained(self):
        for side,trigger,stop,target in [('BUY',100.01,100.,100.02),('SELL',100.01,100.02,100.)]:
            with self.subTest(side=side):
                self.assertIsNotNone(self.candidate(side,trigger,stop,target))
