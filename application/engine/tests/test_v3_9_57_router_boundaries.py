"""Routing metadata and batch validation, without strategy changes."""
import json
import unittest
from types import SimpleNamespace as NS,MappingProxyType
from unittest.mock import Mock
from regime_router import RegimeRouter
from patterns import PatternType


def pattern(name='Sweep',ptype='SMC',grade='A'):
    return NS(name=name,ptype=NS(value=ptype),_grade=grade)

class Alias:
    def __init__(self,text):self.text=text;self.calls=0
    def __str__(self):self.calls+=1;return self.text

class RouterBoundaryTests(unittest.TestCase):
    def setUp(self):self.router=RegimeRouter()
    def blocked_name(self,value):self.assertFalse(self.router.evaluate(pattern(name=value),{'name':'NEUTRAL'}).allowed)
    def test_none_name_rejects(self):self.blocked_name(None)
    def test_boolean_name_rejects(self):self.blocked_name(True)
    def test_numeric_name_rejects(self):self.blocked_name(123)
    def test_empty_name_rejects(self):self.blocked_name('')
    def test_blank_name_rejects(self):self.blocked_name(' \n\t ')
    def test_dict_name_rejects(self):self.blocked_name({'name':'Sweep'})
    def test_coerced_name_rejects_without_str_call(self):
        value=Alias('Sweep');self.blocked_name(value);self.assertEqual(value.calls,0)
    def test_coerced_grade_cannot_pass_volatile_gate(self):
        value=Alias('A');self.assertFalse(self.router.evaluate(pattern(grade=value),{'name':'VOLATILE'}).allowed);self.assertEqual(value.calls,0)
    def test_coerced_category_cannot_pass_family_gate(self):
        value=Alias('SMC');self.assertFalse(self.router.evaluate(pattern(ptype=value),{'name':'TRENDING_UP'}).allowed);self.assertEqual(value.calls,0)
    def test_coerced_regime_cannot_select_routing_policy(self):
        value=Alias('NEUTRAL');self.assertFalse(self.router.evaluate(pattern(),{'name':value}).allowed);self.assertEqual(value.calls,0)
    def test_nontext_grade_category_regime_reject(self):
        for value in (None,True,1,[],{}):
            self.assertFalse(self.router.evaluate(pattern(grade=value),{'name':'NEUTRAL'}).allowed)
            self.assertFalse(self.router.evaluate(pattern(ptype=value),{'name':'NEUTRAL'}).allowed)
            self.assertFalse(self.router.evaluate(pattern(),{'name':value}).allowed)
    def test_missing_name_rejects_without_batch_crash(self):
        bad=NS(ptype=NS(value='SMC'),_grade='A');good=pattern()
        routed,reasons=self.router.filter_results({'M15':[bad,good]},{'name':'NEUTRAL'})
        self.assertEqual(routed,{'M15':[good]});self.assertEqual([r['allowed'] for r in reasons],[False,True]);self.assertEqual(reasons[0]['pattern'],'<invalid pattern>')
    def test_none_row_does_not_delete_valid_peers(self):
        good=pattern();routed,reasons=self.router.filter_results({'H1':[None,good]},{'name':'TRENDING_UP'})
        self.assertEqual(routed['H1'],[good]);self.assertFalse(reasons[0]['allowed']);json.dumps(reasons,allow_nan=False)
    def test_invalid_name_logs_safe_text(self):
        bad=pattern(name=Alias('Sweep'));routed,reasons=self.router.filter_results({'M15':[bad]},{'name':'NEUTRAL'})
        self.assertEqual(routed['M15'],[]);self.assertEqual(reasons[0]['pattern'],'<invalid pattern>');self.assertEqual(bad.name.calls,0);json.dumps(reasons,allow_nan=False)
    def test_name_property_validation_error_is_safe(self):
        class Bad:
            ptype=NS(value='SMC');_grade='A'
            @property
            def name(self):raise ValueError('invalid name')
        routed,reasons=self.router.filter_results({'M15':[Bad()]},{'name':'NEUTRAL'})
        self.assertEqual(routed['M15'],[]);self.assertFalse(reasons[0]['allowed'])
    def test_results_must_be_mapping(self):
        for value in (None,[],True,'text'):
            with self.assertRaises(ValueError):self.router.filter_results(value,{'name':'NEUTRAL'})
    def test_none_bucket_typed_failure(self):
        with self.assertRaises(ValueError):self.router.filter_results({'M15':None},{'name':'NEUTRAL'})
    def test_numeric_bucket_typed_failure(self):
        with self.assertRaises(ValueError):self.router.filter_results({'M15':123},{'name':'NEUTRAL'})
    def test_text_bucket_typed_failure(self):
        for value in ('Sweep',b'Sweep'):
            with self.assertRaises(ValueError):self.router.filter_results({'M15':value},{'name':'NEUTRAL'})
    def test_mapping_bucket_typed_failure(self):
        with self.assertRaises(ValueError):self.router.filter_results({'M15':{'Sweep':pattern()}},{'name':'NEUTRAL'})
    def test_invalid_timeframe_labels_reject(self):
        for label in (None,True,1,'','  '):
            with self.assertRaises(ValueError):self.router.filter_results({label:[]},{'name':'NEUTRAL'})
    def test_valid_tuples_and_generators_supported(self):
        a,b=pattern('One'),pattern('Two');routed,_=self.router.filter_results({'M15':(a,),'H1':(p for p in [b])},{'name':'NEUTRAL'})
        self.assertEqual(routed,{'M15':[a],'H1':[b]})
    def test_mapping_proxy_inputs_supported(self):
        p=pattern();routed,_=self.router.filter_results(MappingProxyType({'M15':[p]}),MappingProxyType({'name':'NEUTRAL'}));self.assertEqual(routed['M15'],[p])
    def test_enum_pattern_category_supported(self):
        p=pattern();p.ptype=PatternType.SMC;self.assertTrue(self.router.evaluate(p,{'name':'TRENDING_UP'}).allowed)
    def test_lowercase_identity_behavior_retained(self):
        self.assertTrue(self.router.evaluate(pattern(ptype='smc',grade='a'),{'name':'volatile'}).allowed)
    def test_missing_grade_default_c_retained(self):
        p=pattern();del p._grade;self.assertTrue(self.router.evaluate(p,{'name':'NEUTRAL'}).allowed);self.assertFalse(self.router.evaluate(p,{'name':'VOLATILE'}).allowed)
    def test_range_breakout_words_still_block(self):
        for word in self.router.BREAKOUT_WORDS:self.assertFalse(self.router.evaluate(pattern(name='Setup '+word),{'name':'RANGING'}).allowed)
    def test_volatile_grade_and_family_policy_retained(self):
        self.assertTrue(self.router.evaluate(pattern(),{'name':'VOLATILE'}).allowed)
        self.assertFalse(self.router.evaluate(pattern(grade='B'),{'name':'VOLATILE'}).allowed)
        self.assertFalse(self.router.evaluate(pattern(ptype='CANDLE'),{'name':'VOLATILE'}).allowed)
    def test_unknown_metadata_still_blocks(self):
        self.assertFalse(self.router.evaluate(pattern(),{'name':'UNKNOWN'}).allowed)
        self.assertFalse(self.router.evaluate(pattern(ptype='MAGIC'),{'name':'NEUTRAL'}).allowed)
        self.assertFalse(self.router.evaluate(pattern(grade='Z'),{'name':'NEUTRAL'}).allowed)
    def test_valid_inputs_and_pattern_references_not_mutated(self):
        p=pattern();before=dict(vars(p));rows={'M15':[p]};routed,reasons=self.router.filter_results(rows,{'name':'NEUTRAL'})
        self.assertEqual(vars(p),before);self.assertEqual(rows,{'M15':[p]});self.assertIs(routed['M15'][0],p);self.assertEqual(reasons[0]['pattern'],'Sweep')
    def test_generator_failure_is_not_silently_skipped(self):
        def rows():yield pattern();raise RuntimeError('source iteration failed')
        with self.assertRaises(RuntimeError):self.router.filter_results({'M15':rows()},{'name':'NEUTRAL'})
    def test_operational_metadata_failure_propagates(self):
        class Broken:
            @property
            def ptype(self):raise RuntimeError('metadata service failed')
        with self.assertRaises(RuntimeError):self.router.evaluate(Broken(),{'name':'NEUTRAL'})

if __name__=='__main__':unittest.main()
