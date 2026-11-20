"""Calibration posterior arithmetic, refit publication and persisted schema."""
import copy
import json
import math
import tempfile
import unittest
from dataclasses import asdict
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch
import numpy as np
from calibration import BinnedCalibrator,CalibrationBin


def overflow_model(probability=0.):
    c=BinnedCalibrator(edges=(0,101),prior_wins=0.,prior_total=1e308)
    c.bins=[CalibrationBin(0.,101.,10**307,10**308,probability)]
    return c

def payload(c):
    return dict(edges=c.edges,prior_wins=c.prior_wins,prior_total=c.prior_total,
                fitted_through=c.fitted_through,bins=[asdict(b) for b in c.bins])

class CalibrationStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'model.json'
    def test_overflow_denominator_cannot_predict_zero(self):
        with self.assertRaises(ValueError):overflow_model().predict(80)
    def test_overflow_denominator_cannot_evaluate(self):
        with self.assertRaises(ValueError):overflow_model().evaluate([{'confidence':80.,'won':True}])
    def test_overflow_denominator_save_preserves_existing_file(self):
        self.path.write_text('old model')
        with self.assertRaises(ValueError):overflow_model().save(self.path)
        self.assertEqual(self.path.read_text(),'old model')
    def test_overflow_denominator_load_rejects(self):
        data=json.dumps(payload(overflow_model()));self.path.write_text(data)
        with self.assertRaises(ValueError):BinnedCalibrator.load(self.path)
        self.assertEqual(self.path.read_text(),data)
    def test_huge_direct_sample_count_typed_rejection(self):
        c=BinnedCalibrator(edges=(0,101));c.bins=[CalibrationBin(0.,101.,0,10**400,0.)]
        with self.assertRaises(ValueError):c.predict(80)
    def test_nonzero_prior_underflow_on_construction_rejects(self):
        with self.assertRaises(ValueError):BinnedCalibrator(prior_wins=Fraction(1,10**400))
    def test_nonzero_edge_underflow_on_construction_rejects(self):
        with self.assertRaises(ValueError):BinnedCalibrator(edges=(-Fraction(1,10**400),101))
    def test_raw_posterior_underflow_rejects_empty_fit(self):
        c=BinnedCalibrator(edges=(0,101),prior_wins=5e-324,prior_total=2)
        with self.assertRaises(ValueError):c.fit([])
        self.assertEqual(c.bins,[]);self.assertIsNone(c.fitted_through)
    def test_failed_refit_preserves_valid_model_and_cutoff(self):
        c=BinnedCalibrator(edges=(0,101),prior_wins=5e-324,prior_total=2).fit([{'confidence':80.,'won':True}],fitted_through='old')
        before=copy.deepcopy(payload(c));old_bins=c.bins;old_prediction=c.predict(80)
        with self.assertRaises(ValueError):c.fit([{'confidence':80.,'won':False}],fitted_through='new')
        self.assertEqual(payload(c),before);self.assertIs(c.bins,old_bins);self.assertEqual(c.predict(80),old_prediction)
    def test_candidate_validation_failure_preserves_state(self):
        c=BinnedCalibrator(edges=(0,101)).fit([{'confidence':80.,'won':True}],fitted_through='old');before=copy.deepcopy(payload(c))
        with patch.object(BinnedCalibrator,'_validate_model',side_effect=ValueError('candidate')),self.assertRaises(ValueError):c.fit([{'confidence':80.,'won':False}],fitted_through='new')
        self.assertEqual(payload(c),before)
    def test_generator_failure_preserves_state(self):
        c=BinnedCalibrator(edges=(0,101)).fit([{'confidence':80.,'won':True}],fitted_through='old');before=copy.deepcopy(payload(c))
        def rows():yield {'confidence':80.,'won':False};raise RuntimeError('source failed')
        with self.assertRaises(RuntimeError):c.fit(rows(),fitted_through='new')
        self.assertEqual(payload(c),before)
    def test_posterior_interrupt_does_not_publish_partial_bins(self):
        c=BinnedCalibrator(edges=(0,60,101)).fit([{'confidence':80.,'won':True}]);before=copy.deepcopy(payload(c))
        real=BinnedCalibrator._posterior_probability;calls=[]
        def compute(*args):
            calls.append(1)
            if len(calls)==2:raise KeyboardInterrupt()
            return real(*args)
        with patch.object(BinnedCalibrator,'_posterior_probability',side_effect=compute),self.assertRaises(KeyboardInterrupt):c.fit([{'confidence':50.,'won':False}])
        self.assertEqual(payload(c),before)
    def test_mutated_numpy_priors_normalize_on_successful_fit(self):
        c=BinnedCalibrator(edges=(0,101));c.prior_wins=np.float32(1);c.prior_total=np.float32(2)
        c.fit([{'confidence':80.,'won':True}]);self.assertIs(type(c.prior_wins),float);self.assertIs(type(c.prior_total),float);self.assertEqual(c.predict(80),.666667)
    def test_successful_refit_updates_cutoff_and_model(self):
        c=BinnedCalibrator(edges=(0,101)).fit([{'confidence':80.,'won':True}],fitted_through='old')
        returned=c.fit([{'confidence':80.,'won':False}],fitted_through='new')
        self.assertIs(returned,c);self.assertEqual(c.fitted_through,'new');self.assertEqual(c.predict(80),.333333)
    def test_true_zero_posterior_remains_valid(self):
        c=BinnedCalibrator(edges=(0,101),prior_wins=0,prior_total=2).fit([]);self.assertEqual(c.predict(80),0)
    def test_true_one_posterior_remains_valid(self):
        c=BinnedCalibrator(edges=(0,101),prior_wins=2,prior_total=2).fit([]);self.assertEqual(c.predict(80),1)
    def test_supported_subnormal_ratio_can_round_to_zero(self):
        c=BinnedCalibrator(edges=(0,101),prior_wins=5e-324,prior_total=1).fit([]);self.assertEqual(c.predict(80),0)
    def test_representable_small_probability_rounding_unchanged(self):
        c=BinnedCalibrator(edges=(0,101),prior_wins=1e-8,prior_total=1).fit([]);self.assertEqual(c.predict(80),0)
    def test_large_representable_aggregate_supported(self):
        c=BinnedCalibrator(edges=(0,101),prior_wins=0,prior_total=1e307);c.bins=[CalibrationBin(0.,101.,10**306,10**307,.05)]
        self.assertEqual(c.predict(80),.05)
    def test_normal_default_bins_and_prior_unchanged(self):
        c=BinnedCalibrator().fit([{'confidence':80.,'won':True},{'confidence':80.,'won':False}])
        self.assertEqual(c.predict_details(80)['probability'],.5);self.assertEqual(c.predict_details(80)['samples'],2)
    def test_missing_top_level_fields_typed_error(self):
        self.path.write_text('{}')
        with self.assertRaises(ValueError):BinnedCalibrator.load(self.path)
    def test_missing_each_required_field_typed_error(self):
        valid=payload(BinnedCalibrator(edges=(0,101)).fit([]))
        for name in ('edges','prior_wins','prior_total','bins'):
            data=dict(valid);del data[name];self.path.write_text(json.dumps(data))
            with self.assertRaises(ValueError):BinnedCalibrator.load(self.path)
    def test_nonlist_bin_container_rejects(self):
        data=payload(BinnedCalibrator(edges=(0,101)).fit([]));data['bins']={};self.path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):BinnedCalibrator.load(self.path)
    def test_nonobject_bin_rejects(self):
        data=payload(BinnedCalibrator(edges=(0,101)).fit([]));data['bins']=[None];self.path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):BinnedCalibrator.load(self.path)
    def test_boolean_counts_reject(self):
        data=payload(BinnedCalibrator(edges=(0,101)).fit([]));data['bins'][0]['wins']=False;self.path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):BinnedCalibrator.load(self.path)
    def test_inconsistent_probability_rejects(self):
        data=payload(BinnedCalibrator(edges=(0,101)).fit([]));data['bins'][0]['probability']=.4;self.path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):BinnedCalibrator.load(self.path)
    def test_io_failure_not_disguised_as_model_data(self):
        with self.assertRaises(FileNotFoundError):BinnedCalibrator.load(self.path)
    def test_valid_persistence_and_metadata_retained(self):
        c=BinnedCalibrator(edges=(0,101)).fit([{'confidence':80.,'won':True}],fitted_through='2025-01-31');c.save(self.path);loaded=BinnedCalibrator.load(self.path)
        self.assertEqual(payload(loaded),payload(c));self.assertEqual(loaded.evaluate([{'confidence':80.,'won':False}]),c.evaluate([{'confidence':80.,'won':False}]))
    def test_root_extension_metadata_ignored_as_before(self):
        data=payload(BinnedCalibrator(edges=(0,101)).fit([]));data['annotation']='optional';self.path.write_text(json.dumps(data))
        self.assertEqual(BinnedCalibrator.load(self.path).predict(80),.5)
    def test_bad_input_rows_do_not_mutate_model(self):
        c=BinnedCalibrator(edges=(0,101)).fit([]);before=copy.deepcopy(payload(c));rows=[{'confidence':80.,'won':True},{'confidence':math.nan,'won':False}]
        with self.assertRaises(ValueError):c.fit(rows)
        self.assertEqual(payload(c),before)

if __name__=='__main__':unittest.main()
