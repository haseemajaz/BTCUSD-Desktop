"""Synthetic display-retention and transport-observation tests; no MT5 orders."""
import unittest,tempfile,copy
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch

class WorkspaceBoundaryTests(unittest.TestCase):
    def setUp(self):
        import server
        self.s=server;t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.stamp=datetime.now(timezone.utc).isoformat()
        for name,value in [('DATA_DIR',Path(t.name)),('workspace_cache',{'retained':'previous'}),('workspace_last_saved',0.),('state',copy.deepcopy(server.state)),('terminal_cache',dict(symbol='BTCUSD',timeframes={'M15':[dict(t=self.stamp,o=100,h=101,l=99,c=100)]}))]:
            pp=patch.object(server,name,value);pp.start();self.addCleanup(pp.stop)
        self.snapshot=dict(symbol='BTCUSD',price=100,bid=99.9,ask=100.1,quote_time_utc=self.stamp)
    def remember(self,final=True):
        with patch.object(self.s,'_capture_publication',return_value=(self.snapshot,{'ready':True})),patch.object(self.s,'_finish_publication',return_value={'ready':final}):self.s._remember_workspace()
    def retained(self):self.assertEqual(self.s.workspace_cache,{'retained':'previous'});self.assertFalse((self.s.DATA_DIR/'last-good-workspace.json').exists())
    def test_invalidated_publication_keeps_last_good_display(self):
        self.remember(False);self.retained()
    def test_changed_terminal_symbol_keeps_last_good_display(self):
        self.s.terminal_cache['symbol']='OTHER';self.remember();self.retained()
    def test_invalid_candle_geometry_keeps_last_good_display(self):
        self.s.terminal_cache['timeframes']['M15'][0]['h']=98;self.remember();self.retained();self.assertTrue(self.s.state['diag'].get('display_cache_error'))
    def test_naive_candle_time_keeps_last_good_display(self):
        self.s.terminal_cache['timeframes']['M15'][0]['t']='2026-10-19T12:00:00';self.remember();self.retained()
    def test_unknown_frame_keeps_last_good_display(self):
        self.s.terminal_cache['timeframes']={'WRONG':[]};self.remember();self.retained()
    def test_bad_snapshot_price_keeps_last_good_display(self):
        self.snapshot['price']=-1;self.remember();self.retained()
    def test_valid_completed_display_can_be_retained(self):
        self.remember();self.assertEqual(self.s.workspace_cache['price'],100);self.assertTrue((self.s.DATA_DIR/'last-good-workspace.json').exists())
    def test_invalid_candidate_does_not_overwrite_existing_file(self):
        p=self.s.DATA_DIR/'last-good-workspace.json';p.write_text('existing sentinel');self.snapshot['price']=float('nan');self.remember();self.assertEqual(p.read_text(),'existing sentinel');self.assertEqual(self.s.workspace_cache,{'retained':'previous'})
    def test_startup_unknown_transport_is_explicit(self):
        self.s.state.update(connected=False,transport_connected=None)
        with patch.object(self.s,'_finish_publication',return_value={'ready':False}):d=self.s.app.test_client().get('/api/workspace').json
        self.assertEqual(d['connection']['transport_state'],'UNKNOWN');self.assertFalse(d['connection']['transport_connected'])
    def test_verified_disconnect_is_distinct_from_unknown(self):
        self.s.state.update(connected=False,transport_connected=False);d=self.s.app.test_client().get('/api/workspace').json
        self.assertEqual(d['connection']['transport_state'],'DISCONNECTED')
    def test_verified_transport_connection_is_explicit(self):
        self.s.state.update(connected=False,transport_connected=True);d=self.s.app.test_client().get('/api/workspace').json
        self.assertEqual(d['connection']['transport_state'],'CONNECTED');self.assertTrue(d['connection']['transport_connected'])
    def test_legacy_connected_observation_remains_compatible(self):
        self.s.state.update(connected=True,transport_connected=None);d=self.s.app.test_client().get('/api/workspace').json
        self.assertEqual(d['connection']['transport_state'],'CONNECTED')

    def test_valid_write_recovers_after_rejected_candidate(self):
        self.snapshot['price']=-1;self.remember();self.retained()
        self.snapshot['price']=100;self.remember()
        self.assertEqual(self.s.workspace_cache['price'],100)
        self.assertNotIn('display_cache_error',self.s.state['diag'])
