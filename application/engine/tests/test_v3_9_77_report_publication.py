"""Report publication contracts; no native terminal, broker, or orders."""
import copy
import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import server
from event_backtester import summarize


class ReportPublicationTests(unittest.TestCase):
    def setUp(self):
        self.saved = copy.deepcopy(server.bt_state)
        self.generation = server._bt_run_generation
        self.token = server.api_token
        self.stopped = server._server_stop.is_set()
        self.addCleanup(self.restore)
        server.api_token = ''
        server._server_stop.clear()
        server.bt_state.update(running=False, step='idle', error='', results=None)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'results.json'
        self.report = summarize([])
        self.path.write_text(json.dumps(self.report))
        self.patcher = patch.object(server, 'RESULTS_FILE', self.path)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def restore(self):
        server.bt_state.clear()
        server.bt_state.update(self.saved)
        server._bt_run_generation = self.generation
        server.api_token = self.token
        server._server_stop.set() if self.stopped else server._server_stop.clear()

    def get(self):
        with server.app.test_client() as c:
            return c.get('/api/backtest/results')

    def unavailable(self, response, status=503):
        self.assertEqual(response.status_code, status)
        self.assertTrue(response.is_json)
        body = response.get_json()
        self.assertIs(body['ready'], False)
        self.assertNotIn('total_r', body)
        self.assertNotIn('result_source', body)

    def test_current_explicit_unavailability_is_not_upgraded(self):
        server.bt_state['results'] = {**self.report, 'ready': False}
        self.unavailable(self.get())

    def test_persisted_explicit_unavailability_is_not_upgraded(self):
        self.path.write_text(json.dumps({**self.report, 'ready': False}))
        self.unavailable(self.get())

    def test_current_readiness_requires_literal_true(self):
        for flag in (0, 1, None, 'true', 'false', [], {}, [True]):
            with self.subTest(flag=flag):
                server.bt_state['results'] = {**self.report, 'ready': flag}
                self.unavailable(self.get())

    def test_persisted_readiness_requires_literal_true(self):
        for flag in (0, 1, None, 'true', 'false', [], {}, [True]):
            with self.subTest(flag=flag):
                self.path.write_text(json.dumps({**self.report, 'ready': flag}))
                self.unavailable(self.get())

    def test_legacy_saved_zero_trade_report_is_unchanged(self):
        r = self.get()
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertIs(body.pop('ready'), True)
        self.assertEqual(body.pop('result_source'), 'persisted_previous_run')
        self.assertEqual(body.pop('summary_consistency'), {'summary': 'not_checked', 'curve': 'not_checked'})
        # Round 77: provenance is a derived boundary field like the
        # three above; a pre-fingerprint report reports unknown/null.
        self.assertEqual(body.pop('provenance'), {'engine': 'unknown', 'data_fingerprint': None})
        self.assertEqual(body, self.report)

    def test_current_literal_ready_preserves_report_and_source(self):
        server.bt_state['results'] = {**self.report, 'ready': True}
        before = copy.deepcopy(server.bt_state)
        r = self.get()
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertIs(body.pop('ready'), True)
        self.assertEqual(body.pop('result_source'), 'current_process')
        self.assertEqual(body.pop('summary_consistency'), {'summary': 'not_checked', 'curve': 'not_checked'})
        self.assertEqual(body.pop('provenance'), {'engine': 'unknown', 'data_fingerprint': None})
        self.assertEqual(body, self.report)
        self.assertEqual(server.bt_state, before)

    def test_saved_literal_ready_is_accepted(self):
        self.path.write_text(json.dumps({**self.report, 'ready': True}))
        self.assertIs(self.get().get_json()['ready'], True)

    def test_saved_read_cannot_borrow_state_after_run_starts(self):
        def read(_):
            with server.bt_lock:
                server.bt_state.update(running=True, step='starting')
            return self.report
        with patch.object(server, 'strict_json_read', side_effect=read):
            response = self.get()
        self.unavailable(response, 409)
        self.assertIs(response.get_json()['running'], True)

    def test_saved_read_rejects_failure_during_io(self):
        def read(_):
            with server.bt_lock:
                server.bt_state.update(step='error', error='new failure')
            return self.report
        with patch.object(server, 'strict_json_read', side_effect=read):
            self.unavailable(self.get(), 409)

    def test_saved_read_rejects_new_result_during_io(self):
        def read(_):
            with server.bt_lock:
                server.bt_state.update(results=dict(self.report), step='done')
            return self.report
        with patch.object(server, 'strict_json_read', side_effect=read):
            self.unavailable(self.get(), 409)

    def test_current_serialization_revalidates_result_reference(self):
        original = server.strict_json_loads
        server.bt_state.update(results=dict(self.report), step='done')
        def decode(text):
            result = original(text)
            with server.bt_lock:
                server.bt_state['results'] = dict(self.report)
            return result
        with patch.object(server, 'strict_json_loads', side_effect=decode):
            self.unavailable(self.get(), 409)

    def test_generation_detects_run_that_returns_to_same_idle_shape(self):
        original = dict(server.bt_state)
        def read(_):
            owner = SimpleNamespace(auxiliary_busy=False, start_auxiliary=lambda f: None)
            with patch.object(server, 'MT5_AVAILABLE', True), patch.object(server, '_web_workers', owner), server.app.test_client() as c:
                self.assertEqual(c.post('/api/backtest/run').status_code, 200)
            with server.bt_lock:
                server.bt_state.clear()
                server.bt_state.update(original)
            return self.report
        with patch.object(server, 'strict_json_read', side_effect=read):
            self.unavailable(self.get(), 409)
        self.assertEqual(server._bt_run_generation, self.generation + 1)

    def test_rejected_start_does_not_increment_generation(self):
        with patch.object(server, 'MT5_AVAILABLE', False), server.app.test_client() as c:
            self.assertEqual(c.post('/api/backtest/run').status_code, 503)
        self.assertEqual(server._bt_run_generation, self.generation)
        self.assertIs(self.get().get_json()['ready'], True)

    def test_duplicate_start_does_not_increment_generation(self):
        server.bt_state['running'] = True
        with patch.object(server, 'MT5_AVAILABLE', True), server.app.test_client() as c:
            self.assertEqual(c.post('/api/backtest/run').status_code, 409)
        self.assertEqual(server._bt_run_generation, self.generation)

    def test_two_thread_run_transition_during_saved_read(self):
        entered, release = threading.Event(), threading.Event()
        responses, errors = [], []
        def read(_):
            entered.set()
            if not release.wait(5):
                raise RuntimeError('test rendezvous timed out')
            return self.report
        def request():
            try: responses.append(self.get())
            except BaseException as exc: errors.append(exc)
        with patch.object(server, 'strict_json_read', side_effect=read):
            thread = threading.Thread(target=request)
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                with server.bt_lock:
                    server.bt_state.update(running=True, step='loading')
            finally:
                release.set()
                thread.join(5)
            self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(len(responses), 1)
        self.unavailable(responses[0], 409)

    def test_deep_current_copy_is_structured_unavailable(self):
        root = cursor = {}
        for _ in range(1500):
            cursor['nested'] = {}
            cursor = cursor['nested']
        server.bt_state['results'] = root
        self.unavailable(self.get())

    def test_serialization_recursion_is_structured_unavailable(self):
        class RecursiveText:
            def __str__(self):
                raise RecursionError('unserializable nesting')
        server.bt_state['results'] = {**self.report, 'diagnostic': RecursiveText()}
        self.unavailable(self.get())

    def test_saved_read_recursion_is_structured_unavailable(self):
        with patch.object(server, 'strict_json_read', side_effect=RecursionError('too deep')):
            self.unavailable(self.get())

    def test_non_object_reports_fail_closed(self):
        for value in ([], 'report', 42, True):
            with self.subTest(value=value):
                self.path.write_text(json.dumps(value))
                self.unavailable(self.get())

    def test_current_denial_never_falls_back_to_saved_report(self):
        server.bt_state['results'] = {**self.report, 'ready': False}
        with patch.object(server, 'strict_json_read') as read:
            self.unavailable(self.get())
        read.assert_not_called()

    def test_running_and_failed_states_never_read_saved_report(self):
        for state in ({'running': True}, {'running': False, 'step': 'error', 'error': 'failed'}):
            with self.subTest(state=state), patch.object(server, 'strict_json_read') as read:
                server.bt_state.update(state)
                self.unavailable(self.get(), 202 if state['running'] else 503)
                read.assert_not_called()

    def test_retry_after_transition_reads_new_stable_result(self):
        original = server.strict_json_read
        def read(path):
            result = original(path)
            server.bt_state.update(results=dict(self.report), step='done')
            return result
        with patch.object(server, 'strict_json_read', side_effect=read):
            self.unavailable(self.get(), 409)
        r = self.get()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['result_source'], 'current_process')
