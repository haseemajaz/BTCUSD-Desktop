"""v90 execution lease, immutable review and broker economics regressions.
All broker calls are synthetic. Never connects to a terminal or places a trade.
"""
from test_desktop_v3988 import DemoExecutionTests as _Fixture, NS
from auto_trader import Limits, Blocked, Journal
from desktop_app import SetupAPI
from datetime import timedelta
from unittest.mock import patch
import unittest

IDENTITY = dict(login=123, server='Fake-Demo', currency='USD', symbol='BTCUSD')

class BoundaryRegressionTests(unittest.TestCase):
    setUp = _Fixture.setUp
    arm = _Fixture.arm
    signal = _Fixture.signal

    def assert_no_send(self, *, reserved=False):
        self.assertFalse(self.t.step())
        self.assertEqual(self.b.sends, [])
        if reserved:
            self.assertFalse(self.t.armed)
            with self.j.db() as db:
                self.assertEqual(db.execute('SELECT status FROM intents').fetchone()[0], 'NOT_SENT')

    def delay_generation(self, seconds):
        delayed=[False]
        def generation():
            if not delayed[0]:
                self.when += timedelta(seconds=seconds)
                delayed[0]=True
            return 1
        self.b.generation = generation

    def test_slow_final_generation_read_blocks_stale_send(self):
        self.arm(); self.signal(); self.delay_generation(20); self.assert_no_send(reserved=True)

    def test_wall_clock_rollback_during_last_checks_blocks(self):
        self.arm(); self.signal(); self.delay_generation(-1); self.assert_no_send(reserved=True)

    def test_monotonic_deadline_blocks_even_when_wall_clock_is_frozen(self):
        self.arm(); self.signal()
        with patch('auto_trader.time.monotonic', side_effect=[100., 103.]):
            self.assert_no_send(reserved=True)

    def test_signal_expiry_during_final_read_blocks(self):
        self.arm(); row=self.signal(); row['expires_utc']=(self.when+timedelta(seconds=1)).isoformat()
        self.delay_generation(1.5); self.assert_no_send(reserved=True)

    def test_newswindow_entered_during_final_reads_blocks(self):
        # The signal advances the fixture clock by two seconds after arming.
        (self.path/'news_calendar.csv').write_text('time_utc,currency,impact,title\n'+(self.when+timedelta(minutes=30,seconds=3)).isoformat()+',USD,HIGH,Test\n')
        self.arm(); self.signal()
        # Gate's default pre-event window is 30 minutes.
        self.delay_generation(1.5); self.assert_no_send(reserved=True)

    def test_slow_final_news_parse_blocks(self):
        self.arm();self.signal();original=self.t._news;calls=[0]
        def news(now):
            calls[0]+=1;result=original(now)
            if calls[0]==3:self.when+=timedelta(seconds=20)
            return result
        self.t._news=news;self.assert_no_send(reserved=True)

    def test_slow_final_calculator_blocks(self):
        self.arm();self.signal();original=self.b.order_calc_margin;calls=[0]
        def margin(*args):
            calls[0]+=1
            if calls[0]==2:self.when+=timedelta(seconds=20)
            return original(*args)
        self.b.order_calc_margin=margin;self.assert_no_send(reserved=True)

    def during_final_margin(self, callback):
        original=self.b.order_calc_margin;calls=[0]
        def margin(*args):
            calls[0]+=1
            if calls[0]==2:callback()
            return original(*args)
        self.b.order_calc_margin=margin

    def test_position_appearing_during_final_risk_calculation_blocks(self):
        self.arm();self.signal();self.during_final_margin(lambda:setattr(self.b,'positions',(NS(ticket=1),)))
        self.assert_no_send(reserved=True)

    def test_pending_order_appearing_during_final_risk_calculation_blocks(self):
        self.arm();self.signal();self.during_final_margin(lambda:setattr(self.b,'orders',(NS(ticket=1),)))
        self.assert_no_send(reserved=True)

    def test_account_switch_during_final_risk_calculation_blocks(self):
        self.arm();self.signal();self.during_final_margin(lambda:setattr(self.b.account,'server','Other-Demo'))
        self.assert_no_send(reserved=True)

    def test_margin_decrease_during_final_risk_calculation_blocks(self):
        self.arm();self.signal();self.during_final_margin(lambda:setattr(self.b.account,'margin_free',8999.))
        self.assert_no_send(reserved=True)

    def test_permission_revoked_during_final_risk_calculation_blocks(self):
        self.arm();self.signal();self.during_final_margin(lambda:setattr(self.b.account,'trade_expert',False))
        self.assert_no_send(reserved=True)

    def test_quote_changes_during_final_risk_calculation_blocks(self):
        self.arm();self.signal();tick=self.b.tick
        self.during_final_margin(lambda:setattr(self.b,'tick',lambda:{**tick(),'bid':99.9}))
        self.assert_no_send(reserved=True)

    def test_connection_replaced_during_final_risk_calculation_blocks(self):
        self.arm();self.signal();self.during_final_margin(lambda:setattr(self.b,'generation',lambda:2))
        self.assert_no_send(reserved=True)

    def test_publication_expires_during_final_risk_calculation_blocks(self):
        self.arm();self.signal();self.during_final_margin(lambda:setattr(self.s,'ready',False))
        self.assert_no_send(reserved=True)

    def test_precision_smaller_than_digits_cannot_round_stops(self):
        self.arm(); self.signal(sl=90.001,tp=125.001);self.b.info.trade_tick_size=.001;self.assert_no_send()

    def test_point_inconsistent_with_digits_blocks(self):
        self.arm();self.signal();self.b.info.point=.1;self.assert_no_send()

    def test_nonrepresentable_tick_blocks_even_when_stop_is_on_grid(self):
        self.arm();self.signal();self.b.info.trade_tick_size=.025;self.assert_no_send()

    def test_valid_coarser_grid_preserves_exact_strategy_levels(self):
        self.arm();self.signal(sl=90.05,tp=125.05);self.b.info.trade_tick_size=.05
        self.assertTrue(self.t.step());self.assertEqual(self.b.sends[0]['sl'],90.05);self.assertEqual(self.b.sends[0]['tp'],125.05)

    def test_approximately_on_grid_does_not_authorize_silent_rounding(self):
        self.arm();self.signal(sl=90.000000001);self.assert_no_send()

    def test_sell_precision_mismatch_cannot_round_protection(self):
        self.arm();self.s.snapshot['diag']['final_vote']['side']='SELL'
        self.signal(signal='SELL',direction='BEARISH',sl=110.001,tp=75.001)
        self.b.info.trade_tick_size=.001;self.assert_no_send()

    def test_invalid_individual_stop_freeze_values_not_hidden_by_max(self):
        for field,value in [('trade_freeze_level',-1),('trade_freeze_level',float('nan')),('trade_stops_level',True),('trade_freeze_level',False)]:
            with self.subTest(field=field,value=value):
                self.setUp();self.arm();self.signal();setattr(self.b.info,field,value);self.assert_no_send()

    def test_boolean_filling_mask_rejected(self):
        self.arm();self.signal();self.b.info.filling_mode=True;self.assert_no_send()

    def test_increased_loss_within_budget_still_cannot_exceed_reserved_risk(self):
        self.arm();self.signal();calc=self.b.order_calc_profit
        self.b.on_check=lambda:setattr(self.b,'order_calc_profit',lambda *args:2*calc(*args))
        self.assert_no_send(reserved=True)

    def test_increased_loss_that_changes_lots_is_not_submitted(self):
        self.arm();self.signal();calc=self.b.order_calc_profit
        self.b.on_check=lambda:setattr(self.b,'order_calc_profit',lambda *args:10*calc(*args))
        self.assert_no_send(reserved=True)

    def test_final_broker_margin_recalculation_required(self):
        self.arm();self.signal();self.b.on_check=lambda:setattr(self.b,'margin',10000.)
        self.assert_no_send(reserved=True)

    def test_final_volume_specification_change_blocks(self):
        self.arm();self.signal();self.b.on_check=lambda:setattr(self.b.info,'volume_max',.5)
        self.assert_no_send(reserved=True)

    def test_final_filling_permission_change_blocks(self):
        self.arm();self.signal();self.b.on_check=lambda:setattr(self.b.info,'filling_mode',0)
        self.assert_no_send(reserved=True)

    def test_final_tick_precision_change_blocks(self):
        self.arm();self.signal();self.b.on_check=lambda:setattr(self.b.info,'digits',1)
        self.assert_no_send(reserved=True)

    def test_unavailable_final_broker_loss_blocks(self):
        self.arm();self.signal();self.b.on_check=lambda:setattr(self.b,'order_calc_profit',lambda *args:None)
        self.assert_no_send(reserved=True)

    def test_same_login_different_server_rejects_popup_review(self):
        api=SetupAPI(lambda:self.t);self.assertTrue(api.preview()['ok']);self.b.account.server='Other-Demo'
        result=api.arm(dict(risk_pct=.25,lot_cap=1.,daily_loss_pct=1.,max_trades=3,confirmation=IDENTITY,news_reviewed=True))
        self.assertFalse(result['ok']);self.assertFalse(self.t.armed)

    def test_same_login_different_currency_rejects_popup_review(self):
        self.b.account.currency='EUR'
        with self.assertRaises(Blocked):self.arm()
        self.assertFalse(self.t.armed)

    def test_reviewed_contract_identity_required(self):
        with self.assertRaises(Blocked):
            self.t.arm(self.limits,confirmation={**IDENTITY,'symbol':'BTCUSDm'},news_reviewed=True)
        self.assertFalse(self.t.armed)

    def test_legacy_login_only_phrase_no_longer_authorizes(self):
        with self.assertRaises(Blocked):self.t.arm(self.limits,confirmation='DEMO 123',news_reviewed=True)
        self.assertFalse(self.t.armed)

    def test_boolean_login_in_confirmation_not_an_integer(self):
        self.b.account.login=1
        with self.assertRaises(Blocked):self.t.arm(self.limits,confirmation={**IDENTITY,'login':True},news_reviewed=True)
        self.assertFalse(self.t.armed)

    def test_extra_review_fields_rejected(self):
        with self.assertRaises(Blocked):self.t.arm(self.limits,confirmation={**IDENTITY,'ignored':'x'},news_reviewed=True)

    def test_status_reports_enforced_durable_minima(self):
        self.t.arm(Limits(.25,1.,.3,1),confirmation=IDENTITY,news_reviewed=True)
        self.arm();status=self.t.status()
        self.assertEqual(status['limits']['daily_loss_pct'],.3);self.assertEqual(status['limits']['max_trades'],1)

    def test_requested_risk_above_durable_daily_cap_cannot_arm(self):
        self.t.arm(Limits(.05,1.,.1,1),confirmation=IDENTITY,news_reviewed=True)
        with self.assertRaises(Blocked):self.arm()
        self.assertFalse(self.t.armed)

    def test_transactional_reserve_blocks_unresolved_intent_from_second_owner(self):
        self.arm();self.j.reserve(self.t.key,'first',self.t.day_key,1.,{},10000.,self.limits)
        other=Journal(self.j.path)
        with self.assertRaisesRegex(Blocked,'Unresolved intent'):
            other.reserve(self.t.key,'second',self.t.day_key,1.,{},10000.,self.limits)
        with self.j.db() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM intents').fetchone()[0],1)

    def test_transactional_reserve_allows_completed_intent(self):
        self.arm();self.j.reserve(self.t.key,'first',self.t.day_key,1.,{},10000.,self.limits)
        self.j.finish(self.t.key,'first','DONE',{})
        self.j.reserve(self.t.key,'second',self.t.day_key,1.,{},10000.,self.limits)
        with self.j.db() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM intents').fetchone()[0],2)

# Prevent unittest rediscovering the original imported test class.
del _Fixture
if __name__=='__main__':unittest.main()
