"""v91 remaining-budget, post-send identity and publication regressions.
Synthetic broker only. No terminal, credentials or real orders are used.
"""
from test_desktop_v3988 import DemoExecutionTests as _Fixture, NS
from auto_trader import Limits, Blocked, AutoTrader, Journal
from desktop_host import PublicationSource
from datetime import datetime, timezone
import copy
import threading
import time
import unittest

IDENTITY = dict(login=123, server='Fake-Demo', currency='USD', symbol='BTCUSD')

class RemainingBudgetTests(unittest.TestCase):
    setUp = _Fixture.setUp
    arm = _Fixture.arm
    signal = _Fixture.signal

    def test_external_drawdown_leaves_insufficient_stop_budget(self):
        self.arm(); self.signal(); self.b.account.equity = 9905.
        self.assertFalse(self.t.step()); self.assertEqual(self.b.sends, [])

    def test_external_drawdown_budget_checked_atomically(self):
        self.arm()
        with self.assertRaises(Blocked):
            self.j.reserve(self.t.key, 'external', self.t.day_key, 11., {}, 9910., self.limits)

    def test_equity_loss_is_not_offset_by_unused_reservations(self):
        self.arm(); self.j.reserve(self.t.key, 'old', self.t.day_key, 1., {}, 10000., self.limits)
        self.j.finish(self.t.key, 'old', 'DONE', {})
        with self.assertRaises(Blocked):
            self.j.reserve(self.t.key, 'new', self.t.day_key, 11., {}, 9910., self.limits)

    def test_own_reserved_losses_are_not_counted_twice(self):
        self.arm(); self.j.reserve(self.t.key, 'old', self.t.day_key, 60., {}, 10000., self.limits)
        self.j.finish(self.t.key, 'old', 'DONE', {})
        self.j.reserve(self.t.key, 'new', self.t.day_key, 35., {}, 9940., self.limits)

    def test_reserved_risk_remains_binding_after_equity_gain(self):
        self.arm(); self.j.reserve(self.t.key, 'old', self.t.day_key, 90., {}, 10000., self.limits)
        self.j.finish(self.t.key, 'old', 'DONE', {})
        with self.assertRaises(Blocked):
            self.j.reserve(self.t.key, 'new', self.t.day_key, 11., {}, 11000., self.limits)

    def test_remaining_budget_exact_boundary_is_allowed(self):
        self.arm(); self.j.reserve(self.t.key, 'exact', self.t.day_key, 10., {}, 9910., self.limits)

    def test_nonfinite_reservation_equity_is_rejected(self):
        self.arm()
        for value in (float('nan'), float('inf'), None, True, -1.):
            with self.subTest(value=value), self.assertRaises(Blocked):
                self.j.reserve(self.t.key, str(value), self.t.day_key, 1., {}, value, self.limits)

    def test_tightened_daily_cap_applies_to_remaining_budget(self):
        self.arm(); self.j.day(self.t.key, self.t.day_key, 10000., Limits(.25,1.,.3,3))
        with self.assertRaises(Blocked):
            self.j.reserve(self.t.key, 'tight', self.t.day_key, 11., {}, 9980., self.limits)

    def test_restart_retains_drawdown_anchor(self):
        self.arm(); other=Journal(self.j.path)
        with self.assertRaises(Blocked):
            other.reserve(self.t.key, 'restart', self.t.day_key, 11., {}, 9910., self.limits)

    def test_budget_rejection_inserts_no_intent(self):
        self.arm()
        try:self.j.reserve(self.t.key, 'rejected', self.t.day_key, 11., {}, 9910., self.limits)
        except Blocked:pass
        self.assertFalse(self.j.seen(self.t.key, 'rejected'))

    def test_small_order_still_fits_remaining_budget(self):
        self.arm();self.signal();self.b.account.equity=9950.
        self.assertTrue(self.t.step());self.assertEqual(len(self.b.sends),1)


class PostSendIdentityTests(unittest.TestCase):
    setUp = _Fixture.setUp
    arm = _Fixture.arm
    signal = _Fixture.signal

    def check_uncertain(self, callback):
        self.arm();self.signal();self.b.on_send=callback
        self.assertFalse(self.t.step());self.assertFalse(self.t.armed)
        self.assertEqual(len(self.b.sends),1)
        with self.j.db() as db:
            self.assertEqual(db.execute('SELECT status FROM intents').fetchone()[0], 'REVIEW')
        self.b.account.login=123;self.b.account.server='Fake-Demo';self.b.account.currency='USD'
        self.b.account.trade_mode=0;self.b.positions=()
        with self.assertRaises(Blocked):self.arm()
        self.assertEqual(len(self.b.sends),1)

    def test_account_switch_during_send_requires_review(self):
        self.check_uncertain(lambda:setattr(self.b.account,'login',124))

    def test_server_switch_during_send_requires_review(self):
        self.check_uncertain(lambda:setattr(self.b.account,'server','Other-Demo'))

    def test_currency_switch_during_send_requires_review(self):
        self.check_uncertain(lambda:setattr(self.b.account,'currency','EUR'))

    def test_real_mode_during_send_requires_review(self):
        self.check_uncertain(lambda:setattr(self.b.account,'trade_mode',2))

    def test_disconnected_after_send_requires_review(self):
        self.check_uncertain(lambda:setattr(self.b.terminal,'connected',False))

    def test_generation_change_during_send_requires_review(self):
        self.check_uncertain(lambda:setattr(self.b,'generation',lambda:2))

    def test_account_switch_during_position_read_requires_review(self):
        original=self.b.positions_get
        def positions(**kw):
            result=original(**kw)
            if self.b.sends:self.b.account.server='Other-Demo'
            return result
        self.b.positions_get=positions
        self.check_uncertain(lambda:None)

    def test_unavailable_postsend_account_never_resolves_done(self):
        self.check_uncertain(lambda:setattr(self.b,'account_info',lambda:None))

    def test_contest_mode_during_send_requires_review(self):
        self.check_uncertain(lambda:setattr(self.b.account,'trade_mode',1))

    def test_revoked_permission_after_send_requires_review(self):
        self.check_uncertain(lambda:setattr(self.b.account,'trade_expert',False))

    def test_unavailable_postsend_generation_requires_review(self):
        def unavailable():raise OSError('Synthetic generation failure')
        self.check_uncertain(lambda:setattr(self.b,'generation',unavailable))

    def test_position_read_failure_after_send_requires_review(self):
        def unavailable(**kw):raise OSError('Synthetic position read failure')
        self.check_uncertain(lambda:setattr(self.b,'positions_get',unavailable))

    def test_context_failure_reason_retained_in_journal(self):
        self.arm();self.signal();self.b.on_send=lambda:setattr(self.b.account,'server','Other-Demo')
        self.assertFalse(self.t.step())
        with self.j.db() as db:
            self.assertIn('Account/connection changed',db.execute('SELECT response FROM intents').fetchone()[0])

    def test_postsend_review_survives_new_trader_instance(self):
        self.arm();self.signal();self.b.on_send=lambda:setattr(self.b.account,'server','Other-Demo')
        self.assertFalse(self.t.step());self.b.account.server='Fake-Demo';self.b.positions=()
        replacement=AutoTrader(self.b,self.s,Journal(self.j.path),self.path,clock=self.clock)
        with self.assertRaisesRegex(Blocked,'Uncertain prior submission'):
            replacement.arm(self.limits,confirmation=IDENTITY,news_reviewed=True)

    def test_stable_identity_still_finishes_done(self):
        self.arm();self.signal();self.assertTrue(self.t.step())
        with self.j.db() as db:self.assertEqual(db.execute('SELECT status FROM intents').fetchone()[0],'DONE')


class PublicationVoteTests(unittest.TestCase):
    def setUp(self):
        self.server=NS(state_lock=threading.RLock(),_server_stop=threading.Event(),SCAN_INTERVAL=8,
            state=dict(connected=True,publication_state='READY',last_success_monotonic=time.monotonic(),
                quote_time_utc=datetime.now(timezone.utc).isoformat(),symbol='BTCUSD',feed_generation=1,
                signals=[],account={},diag=dict(final_vote=dict(side='BUY',conflict=False,agreeing_groups=2))))
        self.source=PublicationSource(self.server);self.snap=copy.deepcopy(self.server.state)

    def test_changed_vote_before_guard_rejected(self):
        self.server.state['diag']['final_vote']['side']='WAIT'
        with self.assertRaises(Blocked):
            with self.source.guard(self.snap):pass

    def test_conflict_before_guard_rejected(self):
        self.server.state['diag']['final_vote']['conflict']=True
        with self.assertRaises(Blocked):
            with self.source.guard(self.snap):pass

    def test_vote_change_inside_guard_invalidates_callback(self):
        with self.source.guard(self.snap) as ready:
            self.assertTrue(ready());self.server.state['diag']['final_vote']['agreeing_groups']=1
            self.assertFalse(ready())

    def test_replaced_state_inside_guard_invalidates_callback(self):
        with self.source.guard(self.snap) as ready:
            self.server.state={**self.server.state,'publication_state':'SCANNING'}
            self.assertFalse(ready())

    def test_unrelated_diagnostic_change_does_not_invalidate_vote(self):
        with self.source.guard(self.snap) as ready:
            self.server.state['diag']['worker_note']='test'
            self.assertTrue(ready())

    def test_mutated_signal_inside_guard_invalidates_callback(self):
        with self.source.guard(self.snap) as ready:
            self.server.state['signals'].append({'event_id':'replacement'})
            self.assertFalse(ready())

    def test_mutated_account_inside_guard_invalidates_callback(self):
        with self.source.guard(self.snap) as ready:
            self.server.state['account']['login']=124
            self.assertFalse(ready())

    def test_unchanged_vote_remains_ready(self):
        with self.source.guard(self.snap) as ready:self.assertTrue(ready())


class GuardExecutionIntegrationTests(unittest.TestCase):
    setUp = _Fixture.setUp
    arm = _Fixture.arm
    signal = _Fixture.signal

    def test_changed_final_vote_during_preflight_prevents_submission(self):
        self.arm();self.signal()
        state=copy.deepcopy(self.s.snapshot)
        state.update(connected=True,publication_state='READY',last_success_monotonic=time.monotonic(),
                     quote_time_utc=datetime.now(timezone.utc).isoformat())
        server=NS(state=state,state_lock=threading.RLock(),_server_stop=threading.Event(),SCAN_INTERVAL=8)
        source=PublicationSource(server)
        source.capture=lambda:copy.deepcopy(server.state)
        source.valid=lambda snapshot:True
        self.t.source=source
        self.b.on_check=lambda:server.state['diag']['final_vote'].update(side='WAIT')
        self.assertFalse(self.t.step());self.assertFalse(self.t.armed);self.assertEqual(self.b.sends,[])
        with self.j.db() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM intents').fetchone()[0],0)


del _Fixture
if __name__=='__main__':unittest.main()
