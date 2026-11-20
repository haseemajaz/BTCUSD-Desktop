"""Regression tests for immutable evidence and publication boundaries."""
import copy
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import pandas as pd
from trade_ledger import TradeLedger
from fib_fvg_tracker import update_zone_tracker
from fib_fvg_analysis import _fvg_map
from analysis_export import export_latest_to_desktop
from test_fib_fvg_tracker import packet

NOW=datetime(2026,1,1,11,tzinfo=timezone.utc)
ROW={'Open':100.,'High':102.,'Low':99.,'Close':101.,'Volume':10.}
def logic(score=0.5):return NS(name='Evidence',matched=True,score=score,reason='tested')
def pattern(side='BUY'):
    return NS(timeframe='M15',timestamp=NOW,name='Test',signal=side,confidence=80,entry=100,stop_loss=99 if side=='BUY' else 101,take_profit=102 if side=='BUY' else 98)
def plan(side='BUY'):
    p=pattern(side);return NS(approved=True,reason='approved',entry=p.entry,stop_loss=p.stop_loss,take_profit=p.take_profit,lots=.01,risk_amount=1,risk_pct=.5)

class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=TradeLedger(Path(self.tmp.name)/'ledger.db');self.addCleanup(self.db.close)
    def record(self,row=None,evaluations=None,open_time=NOW,close_time=NOW+timedelta(minutes=15),timeframe='M15'):
        return self.db.record_candle('BTCUSD',timeframe,open_time,close_time,ROW if row is None else row,[logic()] if evaluations is None else evaluations)
    def test_duplicate_candle_preserves_original_logic(self):
        cid=self.record();self.record({**ROW,'Close':100.5},[logic(.9)])
        stored=self.db.db.execute('SELECT score FROM candle_logic WHERE candle_id=?',(cid,)).fetchone()
        self.assertEqual(stored['score'],.5)
    def test_new_observations_preserve_both_versions(self):
        self.record();self.record({**ROW,'Close':100.5},[logic(.9)]);self.record({**ROW,'Close':100.5},[logic(.9)])
        self.assertEqual(self.db.db.execute('SELECT COUNT(*) FROM candle_observations').fetchone()[0],2)
    def test_naive_candle_time_rejected(self):
        with self.assertRaises(ValueError):self.record(open_time=NOW.replace(tzinfo=None))
    def test_wrong_interval_rejected(self):
        with self.assertRaises(ValueError):self.record(close_time=NOW+timedelta(minutes=1))
    def test_unknown_timeframe_rejected(self):
        with self.assertRaises(ValueError):self.record(timeframe='BAD')
    def test_boolean_price_rejected(self):
        with self.assertRaises(ValueError):self.record({**ROW,'Low':True})
    def test_boolean_volume_rejected(self):
        with self.assertRaises(ValueError):self.record({**ROW,'Volume':True})
    def test_bad_logic_scores_rejected_before_write(self):
        for score in (float('nan'),float('inf'),-.1,1.1,True,'0.5'):
            with self.subTest(score=score),self.assertRaises(ValueError):self.record(evaluations=[logic(score)])
        self.assertEqual(self.db.summary()['candles'],0)
    def test_duplicate_logic_names_rejected(self):
        with self.assertRaises(ValueError):self.record(evaluations=[logic(),logic()])
    def test_nonboolean_logic_match_rejected(self):
        x=logic();x.matched='false'
        with self.assertRaises(ValueError):self.record(evaluations=[x])
    def test_wrong_signal_identity_rejected(self):
        sid=self.db.record_signal('BTCUSD',pattern(),plan(),{})
        with self.assertRaises(ValueError):self.db.open_paper_trade(sid,'BTCUSD',pattern('SELL'),plan('SELL'))
    def test_missing_stored_signal_rejected(self):
        p=pattern();sid=self.db.make_signal_id('BTCUSD',p)
        with self.assertRaises(ValueError):self.db.open_paper_trade(sid,'BTCUSD',p,plan())
    def test_valid_trade_identity_allowed(self):
        p=pattern();sid=self.db.record_signal('BTCUSD',p,plan(),{})
        self.assertIsNotNone(self.db.open_paper_trade(sid,'BTCUSD',p,plan()))

class ZoneTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.state=Path(self.tmp.name)/'state.json';self.events=Path(self.tmp.name)/'events.json'
    def update(self,p):return update_zone_tracker(p,self.state,self.events,expire_after_cycles=1,now=NOW)
    def test_unavailable_frame_does_not_expire_zone(self):
        self.update(packet());r=self.update({'timeframes':{}})
        self.assertEqual(r['state']['active_count'],1)
    def test_not_ready_frame_does_not_expire_zone(self):
        self.update(packet());r=self.update({'timeframes':{'H1':{'ready':False,'fair_value_gaps':[]}}})
        self.assertEqual(r['state']['active_count'],1)
    def test_observed_empty_frame_expires_zone(self):
        self.update(packet());r=self.update({'timeframes':{'H1':{'fair_value_gaps':[]}}})
        self.assertEqual(r['state']['active_count'],0)
    def test_persisted_invalid_geometry_rejected(self):
        self.update(packet());d=json.loads(self.state.read_text());next(iter(d['zones'].values()))['high']=1;self.state.write_text(json.dumps(d))
        with self.assertRaises(ValueError):self.update(packet())
    def test_persisted_unknown_state_rejected(self):
        self.update(packet());d=json.loads(self.state.read_text());next(iter(d['zones'].values()))['state']='BOGUS';self.state.write_text(json.dumps(d))
        with self.assertRaises(ValueError):self.update(packet())
    def test_zero_width_zone_not_admitted(self):
        p=packet();p['timeframes']['H1']['fair_value_gaps'][0]['high']=100
        self.assertEqual(self.update(p)['state']['active_count'],0)
    def test_subcent_fvg_survives_producer(self):
        df=pd.DataFrame({'Open':[100,100.001,100.002],'High':[100.001,100.003,100.004],'Low':[99.999,100,100.002],'Close':[100,100.002,100.003],'Volume':[10,10,10]},index=pd.date_range(NOW,periods=3,freq='h'))
        rows=_fvg_map(df,100.003,.01)
        self.assertTrue(rows);self.assertLess(rows[0]['low'],rows[0]['high']);self.assertAlmostEqual(rows[0]['gap_size'],.001)

class ExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.source=Path(self.tmp.name)/'source.json';self.source.write_text('{"symbol":"BTCUSD","generated_utc":"2026-01-01T11:00:00+00:00"}')
    def test_same_second_exports_do_not_overwrite(self):
        class FixedDate:
            @staticmethod
            def now():return NOW
        with patch('analysis_export.datetime',FixedDate):
            a=export_latest_to_desktop(self.source,self.tmp.name);b=export_latest_to_desktop(self.source,self.tmp.name)
        self.assertNotEqual(a,b);self.assertTrue(a.exists() and b.exists())
    def test_export_can_use_checked_snapshot_without_rereading_source(self):
        with patch('analysis_export.strict_json_read',side_effect=AssertionError('reread')):
            result=export_latest_to_desktop(self.source,self.tmp.name,snapshot={'symbol':'CHECKED'})
        self.assertIn('CHECKED',result.read_text())
    def test_invalid_snapshot_has_no_output_side_effect(self):
        destination=Path(self.tmp.name)/'out'
        with self.assertRaises(ValueError):export_latest_to_desktop(self.source,destination,snapshot={'price':float('nan')})
        self.assertFalse(destination.exists())

class PublicationTests(unittest.TestCase):
    def setUp(self):
        import server
        self.server=server;old=copy.deepcopy(server.state)
        self.addCleanup(lambda:server.state.update(old))
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
    def test_api_exports_exact_checked_snapshot_when_source_changes(self):
        s=self.server;directory=Path(self.tmp.name);source=directory/'latest_ai_export_source.json'
        checked={'symbol':'CHECKED','generated_utc':datetime.now(timezone.utc).isoformat()};source.write_text(json.dumps(checked))
        def export(**kwargs):
            source.write_text('{"symbol":"REPLACED"}')
            return export_latest_to_desktop(output_directory=directory,**kwargs)
        s.state.update(history_quality={})
        with patch.object(s,'DATA_DIR',directory),patch.object(s,'_publication_gate',return_value={'ready':True}),patch.object(s,'export_latest_to_desktop',side_effect=export),s.app.test_client() as client:
            r=client.post('/api/export-ai-analysis')
        self.assertTrue(r.get_json()['ok']);text=Path(r.get_json()['path']).read_text()
        self.assertIn('CHECKED',text);self.assertNotIn('REPLACED',text)
    def test_api_rechecks_publication_before_export(self):
        s=self.server;directory=Path(self.tmp.name);(directory/'latest_ai_export_source.json').write_text(json.dumps({'generated_utc':datetime.now(timezone.utc).isoformat()}))
        s.state.update(history_quality={})
        with patch.object(s,'DATA_DIR',directory),patch.object(s,'_publication_gate',side_effect=[{'ready':True},{'ready':False}]),patch.object(s,'export_latest_to_desktop') as export,s.app.test_client() as client:r=client.post('/api/export-ai-analysis')
        self.assertEqual(r.status_code,409);export.assert_not_called()
    def test_packet_gate_receives_same_state_as_history_annotation(self):
        s=self.server;path=Path(self.tmp.name)/'latest_radar.json';path.write_text(json.dumps({'generated_utc':datetime.now(timezone.utc).isoformat()}))
        s.state.update(history_quality={'M1':{'status':'OLD'}},history_signal_gate={'blocked':False},timeframes_ready=2)
        seen=[]
        def gate(snapshot=None):
            seen.append(snapshot);s.state['history_quality']={'M1':{'status':'NEW'}}
            return {'ready':True,'reason':'ok'}
        with patch.object(s,'_publication_gate',side_effect=gate):result=s._history_annotated_packet(path)
        self.assertEqual(seen[0]['history_quality'],result['history_quality']);self.assertEqual(result['history_quality']['M1']['status'],'OLD')
    def test_missing_daily_reference_is_not_zero_change(self):
        import textwrap
        lines=Path('server.py').read_text().splitlines()
        a=next(i for i,line in enumerate(lines) if line.strip()=='d1 = chart_data.get("D1")')
        b=next(i for i in range(a+1,len(lines)) if lines[i].strip().startswith('# ── STEP 3'))
        source='\n'.join(lines[a:b])
        env={'chart_data':{},'cur':100.,'daily_price_change':getattr(self.server,'daily_price_change',None)}
        exec(compile(textwrap.dedent(source),'server.py','exec'),env)
        self.assertIsNone(env['change']);self.assertIsNone(env['chg_pct'])
    def test_frontends_show_unavailable_not_zero(self):
        import subprocess
        for filename,name,end,setup,check in [
            ('dashboard.html','rTop','function rBias',"const G={prevP:0,state:{}}; const nodes={};const document={getElementById:id=>nodes[id]||(nodes[id]={style:{}})};", "rTop({price:100,change:null,change_pct:null});if(!nodes.pc.textContent.includes('unavailable'))throw Error(nodes.pc.textContent);rTop({price:100,change:0,change_pct:0});if(!nodes.pc.textContent.includes('+0.00'))throw Error('valid zero lost');"),
            ('market_terminal.html','updateHeader','function ',"const PublicationGuard=require('./publication_guard.js');const nodes={};const $=id=>nodes[id]||(nodes[id]={});const fmt=x=>String(x);const C={packets:{state:PublicationGuard.mark({price:100,connected:true,quote_time_utc:new Date().toISOString(),publication_gate:{ready:true,age_seconds:0,quote_age_seconds:0},change_pct:null})},all:[]};", "updateHeader();if(!nodes['#priceChange'].textContent.includes('unavailable'))throw Error(nodes['#priceChange'].textContent);C.packets.state.change_pct=0;updateHeader();if(!nodes['#priceChange'].textContent.includes('+0.000'))throw Error('valid zero lost');")]:
            text=Path(filename).read_text();a=text.index('function '+name+'(');b=text.index(end,a+len('function '))
            result=subprocess.run(['node','-e',setup+text[a:b]+check],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)

class AdditionalBoundaryTests(unittest.TestCase):
    def test_daily_change_valid_zero_and_positive(self):
        from server import daily_price_change
        frame=pd.DataFrame({'Close':[100.]})
        self.assertEqual(daily_price_change(100.,frame),(100.,0.,0.))
        self.assertEqual(daily_price_change(101.,frame),(100.,1.,1.))
    def test_invalid_daily_reference_returns_unavailable(self):
        from server import daily_price_change
        for ref in (0,-1,float('nan'),float('inf'),True,'100'):
            with self.subTest(ref=ref):self.assertEqual(daily_price_change(100.,pd.DataFrame({'Close':[ref]})),(None,None,None))
    def test_logic_only_revisions_are_observations_not_rewrites(self):
        with tempfile.TemporaryDirectory() as td:
            db=TradeLedger(Path(td)/'ledger.db')
            try:
                cid=db.record_candle('BTCUSD','M15',NOW,NOW+timedelta(minutes=15),ROW,[logic()])
                db.record_candle('BTCUSD','M15',NOW,NOW+timedelta(minutes=15),ROW,[logic(.8)])
                self.assertEqual(db.db.execute('SELECT score FROM candle_logic').fetchone()[0],.5)
                self.assertEqual(db.db.execute('SELECT COUNT(*) FROM candle_observations WHERE candle_id=?',(cid,)).fetchone()[0],2)
            finally:db.close()
    def test_equivalent_offsets_use_one_candle_identity(self):
        with tempfile.TemporaryDirectory() as td:
            db=TradeLedger(Path(td)/'ledger.db')
            try:
                a=db.record_candle('BTCUSD','M15',NOW,NOW+timedelta(minutes=15),ROW,[logic()])
                offset=NOW.astimezone(timezone(timedelta(hours=5)))
                b=db.record_candle('BTCUSD','M15',offset,offset+timedelta(minutes=15),ROW,[logic()])
                self.assertEqual(a,b);self.assertEqual(db.db.execute('SELECT COUNT(*) FROM candle_observations').fetchone()[0],1)
            finally:db.close()
    def test_concurrent_candle_writers_keep_coherent_first_pair(self):
        from concurrent.futures import ThreadPoolExecutor
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'ledger.db';a=TradeLedger(path);b=TradeLedger(path)
            def write(db,close,score):return db.record_candle('BTCUSD','M15',NOW,NOW+timedelta(minutes=15),{**ROW,'Close':close},[logic(score)])
            try:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    x=pool.submit(write,a,100.5,.4);y=pool.submit(write,b,101.,.7);self.assertEqual(x.result(),y.result())
                r=a.db.execute('SELECT close,score FROM candles JOIN candle_logic ON candles.id=candle_id').fetchone()
                self.assertIn(tuple(r),[(100.5,.4),(101.,.7)])
                self.assertEqual(a.db.execute('SELECT COUNT(*) FROM candle_observations').fetchone()[0],2)
            finally:a.close();b.close()
    def test_legacy_rows_are_not_silently_repaired(self):
        with tempfile.TemporaryDirectory() as td:
            db=TradeLedger(Path(td)/'ledger.db')
            try:
                db.record_candle('BTCUSD','M15',NOW,NOW+timedelta(minutes=15),ROW,[logic()])
                with db.db:db.db.execute('DELETE FROM candle_observations');db.db.execute('UPDATE candle_logic SET score=.2')
                db.record_candle('BTCUSD','M15',NOW,NOW+timedelta(minutes=15),ROW,[logic(.9)])
                self.assertEqual(db.db.execute('SELECT score FROM candle_logic').fetchone()[0],.2)
            finally:db.close()
    def test_invalid_zone_observation_does_not_expire_old_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            state=Path(td)/'state.json';events=Path(td)/'events.json'
            update_zone_tracker(packet(),state,events,expire_after_cycles=1,now=NOW)
            bad=packet();bad['timeframes']['H1']['fair_value_gaps'][0]['high']=1
            result=update_zone_tracker(bad,state,events,expire_after_cycles=1,now=NOW)
            self.assertEqual(result['state']['active_count'],1)
    def test_concurrent_exports_have_distinct_complete_files(self):
        from concurrent.futures import ThreadPoolExecutor
        with tempfile.TemporaryDirectory() as td:
            def run(i):return export_latest_to_desktop(output_directory=td,snapshot={'symbol':f'CHECKED-{i}'})
            with ThreadPoolExecutor(max_workers=8) as pool:paths=list(pool.map(run,range(16)))
            self.assertEqual(len(set(paths)),16)
            for i,path in enumerate(paths):self.assertIn(f'CHECKED-{i}',path.read_text());self.assertIn('END OF EXPORT',path.read_text())
