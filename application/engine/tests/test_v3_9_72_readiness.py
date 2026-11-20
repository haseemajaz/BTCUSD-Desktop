"""Unavailable evidence and malformed packet-root publication regressions."""
import copy
import json
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import Mock, patch
import server
from live_safety import evidence_freshness
from analysis_export import render_text, export_latest_to_desktop

NOW=datetime.now(timezone.utc)

def packet(**extra):return {'symbol':'BTCUSDm','generated_utc':NOW.isoformat(),**extra}

class EvidenceReadinessTests(unittest.TestCase):
    def test_fresh_explicit_unavailable_is_not_eligible(self):
        result=evidence_freshness(packet(ready=False),as_of=NOW)
        self.assertFalse(result['ready']);self.assertIn('unavailable',result['reason'].lower())
    def test_malformed_readiness_is_not_truthy_permission(self):
        for ready in [1,0,None,'false','true',[],{},[True]]:
            with self.subTest(ready=ready):self.assertFalse(evidence_freshness(packet(ready=ready),as_of=NOW)['ready'])
    def test_historical_role_does_not_override_explicit_unavailable(self):
        p=packet(ready=False);p['generated_utc']=(NOW-timedelta(days=7)).isoformat()
        self.assertFalse(evidence_freshness(p,as_of=NOW,historical=True)['ready'])
    def test_explicit_true_preserves_fresh_eligibility(self):
        self.assertTrue(evidence_freshness(packet(ready=True),as_of=NOW)['ready'])
    def test_absent_readiness_preserves_legacy_eligibility(self):
        self.assertTrue(evidence_freshness(packet(),as_of=NOW)['ready'])
    def test_unavailable_retains_timestamp_age_for_diagnostics(self):
        p=packet(ready=False);p['generated_utc']=(NOW-timedelta(seconds=10)).isoformat()
        result=evidence_freshness(p,as_of=NOW)
        self.assertFalse(result['ready']);self.assertEqual(result['age_seconds'],10)
    def test_readiness_check_does_not_mutate_evidence(self):
        p=packet(ready=False,signals=[{'context':'diagnostic'}]);original=copy.deepcopy(p)
        evidence_freshness(p,as_of=NOW);self.assertEqual(p,original)

class PublicationReadinessTests(unittest.TestCase):
    def setUp(self):
        # A full discovered suite can outlast the 30-second publication window.
        # Make API fixture time fresh per test; production expiry rules stay intact.
        clock=patch(__name__+'.NOW',datetime.now(timezone.utc))
        clock.start();self.addCleanup(clock.stop)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        old=copy.deepcopy(server.state);self.addCleanup(lambda:server.state.update(old))
        server.state.update(history_quality={},timeframes_ready=8)
        self.gate=patch.object(server,'_publication_gate',return_value={'ready':True,'reason':'healthy'})
        self.gate.start();self.addCleanup(self.gate.stop)
    def export(self,p):
        (self.root/'latest_ai_export_source.json').write_text(json.dumps(p))
        with patch.object(server,'DATA_DIR',self.root),patch.object(server,'export_latest_to_desktop',return_value=self.root/'out.txt') as writer,server.app.test_client() as client:
            response=client.post('/api/export-ai-analysis')
        return response,writer
    def test_current_service_cannot_export_explicitly_blocked_snapshot(self):
        response,writer=self.export(packet(ready=False,signals=[]))
        self.assertEqual(response.status_code,409);writer.assert_not_called();self.assertFalse((self.root/'out.txt').exists())
    def test_current_service_cannot_export_malformed_readiness(self):
        for ready in [1,'false',None,{}]:
            with self.subTest(ready=ready):
                response,writer=self.export(packet(ready=ready));self.assertEqual(response.status_code,409);writer.assert_not_called()
    def test_explicit_true_exports_exact_checked_snapshot(self):
        p=packet(ready=True);response,writer=self.export(p)
        self.assertTrue(response.get_json()['ok']);writer.assert_called_once_with(snapshot=p)
    def test_legacy_snapshot_without_flag_still_exports(self):
        p=packet();response,writer=self.export(p)
        self.assertTrue(response.get_json()['ok']);writer.assert_called_once_with(snapshot=p)
    def test_unavailable_packet_has_unavailable_evidence_gate(self):
        path=self.root/'latest_radar.json';path.write_text(json.dumps(packet(ready=False)))
        result=server._history_annotated_packet(path)
        self.assertIs(result['ready'],False);self.assertFalse(result['evidence_freshness']['ready'])
        self.assertIn('unavailable',result['message'].lower())
    def test_malformed_packet_readiness_is_normalized_to_false(self):
        path=self.root/'latest_radar.json'
        for ready in [1,'false',None,{},[]]:
            with self.subTest(ready=ready):
                path.write_text(json.dumps(packet(ready=ready)))
                self.assertIs(server._history_annotated_packet(path)['ready'],False)
    def test_nonobject_packet_reader_raises_schema_value_error(self):
        path=self.root/'latest_radar.json'
        for root in [[],None,1,'text',True]:
            with self.subTest(root=root):
                path.write_text(json.dumps(root))
                with self.assertRaises(ValueError):server._history_annotated_packet(path)
    def test_all_packet_routes_return_structured_unavailable_for_arrays(self):
        routes={'/api/intelligence':'latest_intelligence.json','/api/radar':'latest_radar.json',
          '/api/candle-matrix':'latest_candle_matrix.json','/api/fib-fvg':'latest_fib_fvg.json',
          '/api/fib-fvg/events':'latest_fib_fvg_events.json','/api/fib-fvg/research':'latest_fib_fvg_research.json',
          '/api/smc-price-action':'latest_smc_price_action.json','/api/ma-rsi':'latest_ma_rsi.json'}
        for name in routes.values():(self.root/name).write_text('[]')
        with patch.object(server,'DATA_DIR',self.root),server.app.test_client() as client:
            for route in routes:
                with self.subTest(route=route):
                    response=client.get(route);self.assertEqual(response.status_code,200)
                    self.assertIs(response.get_json()['ready'],False);self.assertIn('error',response.get_json())
    def test_valid_packet_fields_survive_annotation(self):
        p=packet(ready=True,candidates=[{'note':'preserve'}]);path=self.root/'latest_radar.json';path.write_text(json.dumps(p))
        result=server._history_annotated_packet(path)
        self.assertIs(result['ready'],True);self.assertEqual(result['candidates'],p['candidates'])
    def test_explicit_ready_does_not_override_stale_timestamp(self):
        p=packet(ready=True);p['generated_utc']=(NOW-timedelta(days=1)).isoformat()
        response,writer=self.export(p);self.assertEqual(response.status_code,409);writer.assert_not_called()

class DiagnosticTextTests(unittest.TestCase):
    def test_blocked_text_is_labelled_diagnostic_and_unavailable(self):
        text=render_text(packet(ready=False))
        self.assertIn('PUBLICATION STATUS: UNAVAILABLE',text);self.assertIn('Diagnostic snapshot only',text)
    def test_malformed_readiness_text_is_not_presented_as_eligible(self):
        for ready in [1,'false',None,{}]:
            with self.subTest(ready=ready):self.assertIn('PUBLICATION STATUS: UNAVAILABLE',render_text(packet(ready=ready)))
    def test_eligible_and_legacy_text_output_remains_identical(self):
        self.assertEqual(render_text(packet()),render_text(packet(ready=True)))
    def test_nonobject_rendering_raises_value_error(self):
        for root in [[],None,'text',1]:
            with self.subTest(root=root),self.assertRaises(ValueError):render_text(root)
    def test_direct_blocked_diagnostic_export_keeps_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=export_latest_to_desktop(output_directory=tmp,snapshot=packet(ready=False))
            self.assertIn('PUBLICATION STATUS: UNAVAILABLE',path.read_text())
