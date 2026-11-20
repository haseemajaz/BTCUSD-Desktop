"""Direct legacy Monte Carlo helper: validated, local, nonnegative equity."""
import json,unittest
import numpy as np
from backtest import monte_carlo

class LegacyMonteCarloTests(unittest.TestCase):
    def simulate(self,**changes):
        args=dict(win_rate=50.,avg_win_r=2.,avg_loss_r=-1.,n_trades=8,n_simulations=6,initial_balance=10000.,risk_pct=1.)
        args.update(changes);return monte_carlo(**args)
    def test_nonfinite_win_probability_rejects(self):
        with self.assertRaises(ValueError):self.simulate(win_rate=float('nan'))
    def test_out_of_range_win_probability_rejects(self):
        with self.assertRaises(ValueError):self.simulate(win_rate=101.)
    def test_negative_average_win_rejects(self):
        with self.assertRaises(ValueError):self.simulate(avg_win_r=-2.)
    def test_positive_average_loss_rejects(self):
        with self.assertRaises(ValueError):self.simulate(avg_loss_r=1.)
    def test_boolean_trade_count_rejects(self):
        with self.assertRaises(ValueError):self.simulate(n_trades=True)
    def test_zero_simulation_count_has_typed_validation_error(self):
        with self.assertRaises(ValueError):self.simulate(n_simulations=0)
    def test_nonfinite_derived_equity_cannot_be_published(self):
        with self.assertRaises(ValueError):self.simulate(win_rate=100.,avg_win_r=1e308,avg_loss_r=0.,risk_pct=100.,n_trades=3)
    def test_bankruptcy_cannot_publish_negative_balances(self):
        d=self.simulate(win_rate=0.,avg_win_r=0.,avg_loss_r=-2.,risk_pct=100.)
        self.assertEqual(d['p50'],0.);self.assertTrue(all(x>=0 for row in d['sample_curves'] for x in row))
    def test_helper_does_not_consume_numpy_global_rng(self):
        old=np.random.get_state();self.addCleanup(lambda:np.random.set_state(old));self.simulate();new=np.random.get_state()
        self.assertEqual(old[0],new[0]);np.testing.assert_array_equal(old[1],new[1]);self.assertEqual(old[2:],new[2:])
    def test_default_calls_are_repeatable(self):
        self.assertEqual(self.simulate(),self.simulate())
    def test_profit_classification_uses_unrounded_terminal_balance(self):
        d=self.simulate(win_rate=100.,avg_win_r=1.,avg_loss_r=0.,initial_balance=10.,risk_pct=.000001,n_trades=1)
        self.assertEqual(d['prob_profit'],100.)
    def test_nonzero_risk_precision_loss_rejects(self):
        with self.assertRaises(ValueError):self.simulate(risk_pct=5e-324)
    def test_seed_is_reported_and_explicitly_repeatable(self):
        a=self.simulate(seed=7);self.assertEqual(a,self.simulate(seed=7));self.assertEqual(a['seed'],7)
    def test_invalid_seed_types_reject(self):
        for x in [None,True,1.5,'23',10**400]:
            with self.subTest(seed=x),self.assertRaises(ValueError):self.simulate(seed=x)
    def test_zero_and_negative_integer_seeds_supported(self):
        for x in [0,-23]:
            with self.subTest(seed=x):self.assertEqual(self.simulate(seed=x)['seed'],x)
    def test_zero_average_for_absent_winning_branch_supported(self):
        self.assertLess(self.simulate(win_rate=0.,avg_win_r=0.)['p50'],10000.)
    def test_zero_average_for_absent_losing_branch_supported(self):
        self.assertGreater(self.simulate(win_rate=100.,avg_loss_r=0.)['p50'],10000.)
    def test_active_branch_requires_strict_win_loss_signs(self):
        for args in [dict(avg_win_r=0.),dict(avg_loss_r=0.)]:
            with self.subTest(args=args),self.assertRaises(ValueError):self.simulate(**args)
    def test_boolean_and_text_numeric_controls_reject(self):
        for args in [dict(win_rate=True),dict(win_rate='50'),dict(avg_win_r='2'),dict(avg_loss_r=False),dict(initial_balance='10000'),dict(risk_pct=True)]:
            with self.subTest(args=args),self.assertRaises(ValueError):self.simulate(**args)
    def test_invalid_counts_reject_without_low_level_errors(self):
        for args in [dict(n_trades=0),dict(n_trades=-1),dict(n_trades=1.5),dict(n_simulations=True),dict(n_simulations=-1),dict(n_simulations=1.5)]:
            with self.subTest(args=args),self.assertRaises(ValueError):self.simulate(**args)
    def test_invalid_balance_and_risk_controls_reject(self):
        for args in [dict(initial_balance=0),dict(initial_balance=-1),dict(risk_pct=0),dict(risk_pct=-1),dict(risk_pct=101)]:
            with self.subTest(args=args),self.assertRaises(ValueError):self.simulate(**args)
    def test_nonfinite_coefficients_and_controls_reject(self):
        for key in ['avg_win_r','avg_loss_r','initial_balance','risk_pct']:
            for x in [float('nan'),float('inf')]:
                with self.subTest(key=key,x=x),self.assertRaises(ValueError):self.simulate(**{key:x})
    def test_all_bankrupt_paths_are_rectangular_and_absorbing(self):
        d=self.simulate(win_rate=0.,avg_win_r=0.,avg_loss_r=-2.,risk_pct=100.,n_trades=8)
        self.assertTrue(all(row==[10000.]+[0.]*8 for row in d['sample_curves']))
    def test_exact_half_balance_excluded_from_strict_terminal_loss(self):
        d=self.simulate(win_rate=0.,avg_win_r=0.,avg_loss_r=-.5,risk_pct=100.,n_trades=1)
        self.assertEqual(d['p50'],5000.);self.assertEqual(d['prob_terminal_half_loss'],0.)
    def test_subnormal_bankruptcy_not_lost_to_half_threshold_underflow(self):
        d=self.simulate(win_rate=0.,avg_win_r=0.,avg_loss_r=-2.,risk_pct=100.,initial_balance=5e-324,n_trades=1)
        self.assertEqual(d['prob_terminal_half_loss'],100.)
    def test_independent_model_is_not_labeled_observed_bootstrap(self):
        d=self.simulate();self.assertIn('independent',d['method']);self.assertIn('not an observed-return bootstrap',d['model_limits']);self.assertNotIn('historical_trades',d)
    def test_terminal_metric_legacy_alias_remains_consistent(self):
        d=self.simulate();self.assertEqual(d['prob_ruin'],d['prob_terminal_half_loss']);self.assertIn('not bankruptcy',d['prob_ruin_semantics'])
    def test_one_simulation_is_valid_and_strict_json(self):
        d=self.simulate(n_simulations=1);json.dumps(d,allow_nan=False);self.assertEqual(len(d['sample_curves']),10)
    def test_probability_labels_use_unrounded_losses(self):
        d=self.simulate(win_rate=0.,avg_win_r=0.,avg_loss_r=-.500001,risk_pct=100.,initial_balance=.01,n_trades=1)
        self.assertEqual(d['prob_terminal_half_loss'],100.)
    def test_tiny_nonzero_return_lost_in_addition_rejects(self):
        with self.assertRaises(ValueError):self.simulate(win_rate=100.,avg_win_r=1e-20,avg_loss_r=0.)
    def test_return_underflow_to_zero_change_rejects(self):
        with self.assertRaises(ValueError):self.simulate(win_rate=100.,avg_win_r=5e-324,avg_loss_r=0.,initial_balance=1.,risk_pct=1.)
    def test_helper_does_not_consume_python_global_rng(self):
        import random
        old=random.getstate();self.simulate();self.assertEqual(random.getstate(),old)
