"""Produce actual Flask response fixtures for local actual-page regressions."""
import contextlib, copy, io, json, sys, tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
with contextlib.redirect_stdout(io.StringIO()):
    import server
from event_backtester import summarize

def main():
    saved, generation, token = copy.deepcopy(server.bt_state), server._bt_run_generation, server.api_token
    server.api_token = ''
    report = summarize([])
    fixtures = []
    def idle():server.bt_state.update(running=False, step='idle', error='', results=None)
    def take(name, visible, client):
        response = client.get('/api/backtest/results')
        assert response.is_json
        fixtures.append(dict(name=name, visible=visible, status=response.status_code, body=response.get_json()))
    try:
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, 'RESULTS_FILE', Path(tmp)/'report.json'), server.app.test_client() as c:
            server.RESULTS_FILE.write_text(json.dumps(report));idle();take('legacy saved zero-trade report', True, c)
            server.bt_state['results']={**report, 'ready':True};take('affirmative current zero-trade report',True,c)
            idle();server.RESULTS_FILE.write_text(json.dumps({**report,'ready':False}));take('saved explicit denial',False,c)
            server.bt_state['results']={**report,'ready':False};take('current explicit denial',False,c)
            server.bt_state['results']={**report,'ready':1};take('numeric readiness is not true',False,c)
            root=cursor={}
            for _ in range(1500):cursor['n']={};cursor=cursor['n']
            server.bt_state['results']=root;take('nested current report rejection',False,c)
            idle()
            def starting(_):server.bt_state.update(running=True,step='starting');return report
            with patch.object(server,'strict_json_read',side_effect=starting):take('concurrent start conflict',False,c)
            idle()
            def completed(_):server.bt_state.update(results=dict(report),step='done');return report
            with patch.object(server,'strict_json_read',side_effect=completed):take('concurrent completion conflict',False,c)
            server.bt_state.update(running=True);take('already running stays unavailable',False,c)
            server.bt_state.update(running=False,step='done',results=dict(report));take('stable retry after transition',True,c)
    finally:
        server.bt_state.clear();server.bt_state.update(saved);server._bt_run_generation=generation;server.api_token=token
    print(json.dumps(fixtures))
if __name__=='__main__':main()
