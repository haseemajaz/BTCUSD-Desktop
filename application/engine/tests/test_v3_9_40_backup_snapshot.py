"""Export/clear safety with temporary SQLite and controlled interleavings."""
import io,json,sqlite3,tempfile,threading,unittest
from contextlib import redirect_stdout, closing
from pathlib import Path
from unittest.mock import patch
import database,server

CONFIRM={'confirm':'DELETE BTCUSD RESEARCH DATA'}
class BackupSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=patch.multiple(database,DB_PATH=Path(self.tmp.name)/'scanner.db',DATA_DIR=Path(self.tmp.name));p.start();self.addCleanup(p.stop)
        self.old_stop=server._server_stop.is_set();server._server_stop.clear();self.addCleanup(lambda:server._server_stop.set() if self.old_stop else server._server_stop.clear())
        with redirect_stdout(io.StringIO()):database.init_db()
    def seed(self,name='initial'):
        return database.save_setup(dict(name=name,direction='BUY',timeframe='M1',entry=100,sl=99,tp=102,confidence=85))
    def rows(self,table='setups'):
        conn=database.get_conn()
        try:return [dict(r) for r in conn.execute('SELECT * FROM '+table)]
        finally:conn.close()
    def clear(self,payload=CONFIRM):
        with redirect_stdout(io.StringIO()),server.app.test_client() as client:return client.post('/api/db/clear',json=payload)
    def test_backup_contains_price_tick_evidence(self):
        self.seed();database.save_tick(100,99.9,100.1)
        result=database.export_to_json(backup=True)
        self.assertIn('ticks',result);self.assertEqual(result['ticks']['count'],1)
    def test_backup_is_not_limited_to_ten_thousand_signals(self):
        conn=database.get_conn()
        try:
            conn.executemany("INSERT INTO all_signals (fired_at,fired_ts,name,direction,timeframe,entry,stop_loss,take_profit,confidence) VALUES ('time',1,'s','BULLISH','M1',100,99,102,85)",[()]*10001);conn.commit()
        finally:conn.close()
        result=database.export_to_json(backup=True);self.assertEqual(result['signals']['count'],10001)
    def test_clear_preserves_monotonic_ids(self):
        first=self.seed();r=self.clear();self.assertEqual(r.status_code,200,r.get_json());self.assertGreater(self.seed('new'),first)
    def test_backup_covers_all_deleted_rows_during_writer_interleaving(self):
        self.seed();threads=[];errors=[]
        def late():
            try:self.seed('late')
            except BaseException as exc:errors.append(exc)
        if hasattr(database,'_create_backup'):
            original=database._create_backup
            def hook(*a,**k):
                value=original(*a,**k);t=threading.Thread(target=late);threads.append(t);t.start();return value
            target=patch.object(database,'_create_backup',side_effect=hook)
        else:
            original=server.export_to_json
            def hook(*a,**k):value=original(*a,**k);late();return value
            target=patch.object(server,'export_to_json',side_effect=hook)
        try:
            with target:r=self.clear()
        finally:
            for t in threads:t.join(5)
        self.assertFalse(any(t.is_alive() for t in threads));self.assertEqual(errors,[]);self.assertEqual(r.status_code,200,r.get_json())
        saved=json.loads(Path(r.get_json()['backup']['setups']['path']).read_text())['setups']
        self.assertEqual({x['name'] for x in saved+self.rows()},{'initial','late'})
    def test_nonobject_clear_payload_is_structured_bad_request(self):
        self.seed();r=self.clear(['not','an','object']);self.assertEqual(r.status_code,400);self.assertIsInstance(r.get_json(),dict);self.assertEqual(len(self.rows()),1)
    def test_backup_mode_requires_real_boolean(self):
        for value in ['false',1,[],None]:
            with self.subTest(value=value),self.assertRaises(ValueError):database.export_to_json(backup=value)
    def test_backup_has_verified_full_sqlite_image(self):
        self.seed();database.save_tick(100,99.9,100.1);r=database.export_to_json(backup=True)
        self.assertIn('database',r);self.assertTrue(Path(r['database']['path']).is_file())
        with closing(sqlite3.connect(r['database']['path'])) as c, c:self.assertEqual(c.execute('SELECT count(*) FROM price_ticks').fetchone()[0],1)
    def test_export_analytics_reuses_captured_rows_not_another_query(self):
        self.seed()
        with patch.object(database,'get_backtest_analytics',side_effect=AssertionError('second snapshot')):
            result=database.export_to_json()
        self.assertEqual(json.loads(Path(result['analytics']['path']).read_text())['total'],1)
    def test_normal_export_uses_one_sqlite_read_snapshot(self):
        self.seed();original=database.get_conn;changed=[]
        def mutate():
            with closing(sqlite3.connect(str(database.DB_PATH))) as c, c:
                c.execute("INSERT INTO setups (fired_at,fired_ts,name,direction,timeframe,entry,stop_loss,take_profit,rr,confidence) SELECT fired_at,fired_ts,'late',direction,timeframe,entry,stop_loss,take_profit,rr,confidence FROM setups LIMIT 1")
                c.execute("INSERT INTO all_signals (fired_at,fired_ts,name,direction,timeframe,entry,stop_loss,take_profit,rr,confidence,signal) SELECT fired_at,fired_ts,name,'BULLISH',timeframe,entry,stop_loss,take_profit,rr,confidence,'BUY' FROM setups LIMIT 1")
            changed.append(True)
        class Proxy:
            def __init__(self,c):self.c=c
            def __getattr__(self,k):return getattr(self.c,k)
            def execute(self,sql,*args):
                result=self.c.execute(sql,*args)
                if sql.startswith('SELECT * FROM setups'):
                    values=result.fetchall();mutate()
                    return type('Cursor',(),{'fetchall':lambda self:values})()
                return result
        with patch.object(database,'get_conn',side_effect=lambda:Proxy(original())):r=database.export_to_json()
        self.assertEqual(changed,[True]);self.assertEqual(r['setups']['count'],1);self.assertEqual(r['signals']['count'],0)
        self.assertEqual(json.loads(Path(r['analytics']['path']).read_text())['total'],1);self.assertEqual(len(self.rows()),2)
    def test_manifest_links_all_payloads_to_one_identity(self):
        self.seed();r=database.export_to_json();m=database.verify_export_snapshot(r['directory'])
        for key in ['setups','signals','analytics']:self.assertEqual(json.loads(Path(r[key]['path']).read_text())['snapshot_id'],m['snapshot_id'])
    def test_incomplete_manifest_rejected(self):
        r=database.export_to_json();p=Path(r['manifest']['path']);m=json.loads(p.read_text());m['complete']=False;p.write_text(json.dumps(m))
        with self.assertRaises(ValueError):database.verify_export_snapshot(r['directory'])
    def test_tampered_json_rejected(self):
        self.seed();r=database.export_to_json();Path(r['setups']['path']).write_text('{}')
        with self.assertRaises(ValueError):database.verify_export_snapshot(r['directory'])
    def test_tampered_sqlite_image_rejected(self):
        self.seed();r=database.export_to_json(backup=True)
        with Path(r['database']['path']).open('ab') as f:f.write(b'changed')
        with self.assertRaises(ValueError):database.verify_export_snapshot(r['directory'])
    def test_sqlite_image_preserves_extra_schema_and_autoincrement(self):
        sid=self.seed();conn=database.get_conn()
        try:conn.execute('CREATE TABLE extra (value BLOB)');conn.execute('INSERT INTO extra VALUES (?)',(b'\x00\xff',));conn.commit()
        finally:conn.close()
        r=database.export_to_json(backup=True)
        with closing(sqlite3.connect(r['database']['path'])) as c, c:
            self.assertEqual(c.execute('SELECT value FROM extra').fetchone()[0],b'\x00\xff');self.assertEqual(c.execute("SELECT seq FROM sqlite_sequence WHERE name='setups'").fetchone()[0],sid)
    def test_successful_clear_backup_restores_all_deleted_tables(self):
        self.seed();database.save_all_signal(dict(name='s',direction='BULLISH',signal='BUY',timeframe='M1',entry=100,sl=99,tp=102,confidence=80));database.save_tick(100,99.9,100.1)
        r=database.backup_and_clear();self.assertFalse(r['ids_reset'])
        with closing(sqlite3.connect(r['backup']['database']['path'])) as c, c:
            for table in ['setups','all_signals','price_ticks']:self.assertEqual(c.execute(f'SELECT count(*) FROM {table}').fetchone()[0],1);self.assertEqual(self.rows(table),[])
    def test_backup_file_failure_prevents_clear(self):
        self.seed()
        with patch.object(database,'_atomic_json',side_effect=OSError('disk')):r=self.clear()
        self.assertEqual(r.status_code,500);self.assertEqual(len(self.rows()),1)
    def test_backup_reverified_before_deleting(self):
        self.seed();original=database._create_backup
        def corrupt(conn):
            r=original(conn);Path(r['setups']['path']).write_text('{}');return r
        with patch.object(database,'_create_backup',side_effect=corrupt):r=self.clear()
        self.assertEqual(r.status_code,500);self.assertEqual(len(self.rows()),1)
    def failing_owner(self,commit=False):
        original=database.get_conn;calls=[]
        class Proxy:
            def __init__(self,c):self.c=c;self.deleted=False
            def __getattr__(self,k):return getattr(self.c,k)
            def execute(self,sql,*args):
                if sql.startswith('DELETE FROM'):self.deleted=True
                if not commit and sql=='DELETE FROM all_signals':raise sqlite3.OperationalError('delete fault')
                return self.c.execute(sql,*args)
            def commit(self):
                if commit and self.deleted:raise sqlite3.OperationalError('commit fault')
                return self.c.commit()
        def get():
            c=original();calls.append(c);return Proxy(c) if len(calls)==1 else c
        return patch.object(database,'get_conn',side_effect=get)
    def test_delete_failure_rolls_back_partial_clear(self):
        self.seed();database.save_tick(100,99.9,100.1)
        with self.failing_owner():r=self.clear()
        self.assertEqual(r.status_code,500);self.assertEqual(len(self.rows()),1);self.assertEqual(len(self.rows('price_ticks')),1)
    def test_commit_failure_rolls_back_clear_and_keeps_backup(self):
        self.seed()
        with self.failing_owner(commit=True):r=self.clear()
        self.assertEqual(r.status_code,500);self.assertEqual(len(self.rows()),1)
        folders=list((database.DATA_DIR/'backups').iterdir());self.assertEqual(len(folders),1);database.verify_export_snapshot(folders[0])
    def test_old_setup_id_cannot_resolve_new_post_clear_row(self):
        old=self.seed();database.backup_and_clear();new=self.seed('new')
        self.assertGreater(new,old);self.assertFalse(database.resolve_setup(old,'win',102,2));self.assertEqual(self.rows()[0]['outcome'],'pending')
    def test_confirmation_required_before_any_backup_or_clear(self):
        self.seed()
        with patch.object(database,'backup_and_clear',side_effect=AssertionError('called')):
            for payload in [{},{'confirm':'yes'}]:self.assertEqual(self.clear(payload).status_code,400)
        self.assertEqual(len(self.rows()),1)
    def test_stopping_rejects_clear_without_touching_database(self):
        self.seed();server._server_stop.set();self.assertEqual(self.clear().status_code,503);self.assertEqual(len(self.rows()),1)
    def test_options_clear_remains_side_effect_free(self):
        self.seed()
        with patch.object(database,'backup_and_clear',side_effect=AssertionError('called')),server.app.test_client() as client:self.assertIn(client.options('/api/db/clear').status_code,[200,204])
        self.assertEqual(len(self.rows()),1)
    def test_partial_alias_publication_is_detected_not_certified_coherent(self):
        self.seed();database.export_to_json();self.seed('second');original=database._atomic_json
        def fail(path,payload):
            if Path(path).name=='signals_export.json':raise OSError('publication fault')
            return original(path,payload)
        with patch.object(database,'_atomic_json',side_effect=fail),self.assertRaises(OSError):database.export_to_json()
        with self.assertRaises(ValueError):database.verify_export_snapshot(database.DATA_DIR)
    def test_three_subprocess_publishers_leave_one_verified_generation(self):
        import subprocess,sys
        self.seed();root=Path(__file__).resolve().parents[1];script="import database,sys;from pathlib import Path;database.DB_PATH=Path(sys.argv[1]);database.DATA_DIR=Path(sys.argv[2]);database.export_to_json()"
        workers=[]
        try:
            for _ in range(3):workers.append(subprocess.Popen([sys.executable,'-c',script,str(database.DB_PATH),str(database.DATA_DIR)],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True))
            for w in workers:
                out,err=w.communicate(timeout=20);self.assertEqual(w.returncode,0,err)
        finally:
            for w in workers:
                if w.poll() is None:w.kill()
                w.communicate()
        self.assertFalse(database.verify_export_snapshot(database.DATA_DIR)['backup'])
    def test_normal_signal_limit_is_explicit_not_claimed_full_backup(self):
        conn=database.get_conn()
        try:conn.executemany("INSERT INTO all_signals (fired_at,fired_ts,name,direction,timeframe,entry,stop_loss,take_profit,confidence) VALUES ('time',1,'s','BULLISH','M1',100,99,102,85)",[()]*10001);conn.commit()
        finally:conn.close()
        r=database.export_to_json();self.assertEqual(r['signals']['count'],10000);self.assertTrue(r['signals']['truncated']);self.assertEqual(database.verify_export_snapshot(database.DATA_DIR)['source_counts']['all_signals'],10001)
    def test_nonfinite_raw_backup_data_prevents_deletion(self):
        self.seed();conn=database.get_conn()
        try:conn.execute('UPDATE setups SET confidence=?',(float('inf'),));conn.commit()
        finally:conn.close()
        r=self.clear();self.assertEqual(r.status_code,500);self.assertEqual(len(self.rows()),1)
    def test_backup_directory_sync_failure_prevents_deletion(self):
        self.seed()
        with patch.object(database,'_sync_backup_directory',side_effect=OSError('sync')):r=self.clear()
        self.assertEqual(r.status_code,500);self.assertEqual(len(self.rows()),1)
    def test_verified_reader_returns_captured_payloads_not_later_file_contents(self):
        self.seed();r=database.export_to_json();checked=database.verify_export_snapshot(r['directory'])
        Path(r['setups']['path']).write_text('{}')
        self.assertEqual(checked['payloads']['setups_export.json']['total'],1)
        self.assertEqual(checked['payloads']['setups_export.json']['snapshot_id'],checked['snapshot_id'])
    def test_independent_sqlite_writer_waits_for_clear_reservation(self):
        self.seed();initial=self.rows()[0];original=database._create_backup
        attempted=threading.Event();acquired=threading.Event();errors=[];threads=[]
        def write():
            try:
                with closing(sqlite3.connect(str(database.DB_PATH),timeout=3)) as c, c:
                    attempted.set();c.execute('BEGIN IMMEDIATE');acquired.set()
                    c.execute("INSERT INTO setups (fired_at,fired_ts,name,direction,timeframe,entry,stop_loss,take_profit,rr,confidence) VALUES (?,?,?,?,?,?,?,?,?,?)",(initial['fired_at'],initial['fired_ts'],'cross writer','BUY','M1',100,99,102,2,85))
            except BaseException as exc:errors.append(exc)
        def hook(conn):
            result=original(conn);t=threading.Thread(target=write);threads.append(t);t.start()
            self.assertTrue(attempted.wait(1));self.assertFalse(acquired.wait(.05));return result
        try:
            with patch.object(database,'_create_backup',side_effect=hook):r=database.backup_and_clear()
        finally:
            for t in threads:t.join(4)
        self.assertFalse(any(t.is_alive() for t in threads));self.assertEqual(errors,[]);self.assertTrue(acquired.is_set())
        self.assertEqual([r['name'] for r in self.rows()],['cross writer'])
        self.assertEqual(json.loads(Path(r['backup']['setups']['path']).read_text())['total'],1)
