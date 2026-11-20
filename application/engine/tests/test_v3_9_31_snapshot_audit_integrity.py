from contextlib import closing
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from audit_log import AuditLogger
from data_manager import write_snapshot, load_snapshot, inspect_quality, assert_usable
from integrity_check import verify_manifest, verify_sqlite


def frame(price=100.,zone='UTC'):
    return pd.DataFrame({'Open':[price]*4,'High':[price+2]*4,'Low':[price-1]*4,'Close':[price+1]*4,'Volume':[10.]*4},index=pd.date_range('2025-01-01',periods=4,freq='15min',tz=zone))

class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.data=frame();write_snapshot(self.data,'M15',self.root)
        self.manifest=self.root/'M15.manifest.json'
    def change(self,**updates):
        data=json.loads(self.manifest.read_text());data.update(updates);self.manifest.write_text(json.dumps(data))
    def test_duplicate_manifest_keys_reject(self):
        text=self.manifest.read_text();self.manifest.write_text(text[:-1]+',"schema_version":1}')
        with self.assertRaises(ValueError):load_snapshot(self.root,'M15')
    def test_boolean_schema_rejects(self):
        self.change(schema_version=True)
        with self.assertRaises(ValueError):load_snapshot(self.root,'M15')
    def test_nonobject_manifest_typed_error(self):
        self.manifest.write_text('[]')
        with self.assertRaises(ValueError):load_snapshot(self.root,'M15')
    def test_invalid_creation_timestamp_rejects(self):
        self.change(created_utc='not-a-time')
        with self.assertRaises(ValueError):load_snapshot(self.root,'M15')
    def test_mismatched_quality_count_rejects(self):
        data=json.loads(self.manifest.read_text());data['quality']['rows']=999;self.change(quality=data['quality'])
        with self.assertRaises(ValueError):load_snapshot(self.root,'M15')
    def test_boolean_quality_count_rejects(self):
        data=json.loads(self.manifest.read_text());data['quality']['duplicates']=False;self.change(quality=data['quality'])
        with self.assertRaises(ValueError):load_snapshot(self.root,'M15')
    def test_wrong_quality_endpoint_rejects(self):
        data=json.loads(self.manifest.read_text());data['quality']['end']='2025-01-01T01:00:00+00:00';self.change(quality=data['quality'])
        with self.assertRaises(ValueError):load_snapshot(self.root,'M15')
    def test_hash_and_parse_use_same_bytes_under_file_replacement(self):
        original=Path.read_bytes;changed=[];replacement=frame(200.).to_csv(index_label='time').encode()
        def read(path):
            content=original(path)
            if path.name=='M15.csv' and not changed:
                changed.append(True);path.write_bytes(replacement)
            return content
        with patch.object(Path,'read_bytes',read):loaded=load_snapshot(self.root,'M15')
        self.assertEqual(float(loaded['Close'].iloc[0]),101.)
    def test_writer_digest_binds_owned_csv_not_later_path_read(self):
        original=Path.read_bytes;replacement=frame(200.).to_csv(index_label='time').encode()
        with patch.object(Path,'read_bytes',lambda path:replacement if path.name=='M15.csv' else original(path)):
            manifest=write_snapshot(frame(),'M15',self.root)
        self.assertEqual(manifest['sha256'],hashlib.sha256((self.root/'M15.csv').read_bytes()).hexdigest())
    def test_negative_volume_write_rejected_before_replacement(self):
        data=frame();data['Volume']=-1
        before=(self.root/'M15.csv').read_bytes()
        with self.assertRaises(ValueError):write_snapshot(data,'M15',self.root)
        self.assertEqual((self.root/'M15.csv').read_bytes(),before)
    def test_nonfinite_volume_load_rejects_even_hash_optout(self):
        data=frame();data['Volume']=float('inf');data.to_csv(self.root/'M15.csv',index_label='time')
        with self.assertRaises(ValueError):load_snapshot(self.root,'M15',verify=False)
    def test_boolean_ohlc_not_usable(self):
        data=frame();data[['Open','High','Low','Close']]=True
        with self.assertRaises(ValueError):assert_usable(inspect_quality(data,'M15'))
    def test_nonboolean_verify_control_rejected(self):
        with self.assertRaises(ValueError):load_snapshot(self.root,'M15',verify='false')
    def test_valid_offset_snapshot_roundtrip(self):
        write_snapshot(frame(zone='Asia/Karachi'),'M15',self.root)
        self.assertEqual(len(load_snapshot(self.root,'M15')),4)
    def test_explicit_hash_optout_preserves_quality_gate(self):
        frame(200.).to_csv(self.root/'M15.csv',index_label='time')
        self.assertEqual(float(load_snapshot(self.root,'M15',verify=False)['Close'].iloc[0]),201.)

    def test_cooperating_readers_and_writers_never_accept_mixed_pair(self):
        def writer(price):
            for _ in range(8):write_snapshot(frame(price),'M15',self.root)
        def reader():
            for _ in range(25):
                data=load_snapshot(self.root,'M15');self.assertIn(float(data['Close'].iloc[0]),{101.,201.,301.})
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures=[pool.submit(writer,200.),pool.submit(writer,300.),pool.submit(reader)]
            for f in futures:f.result(timeout=20)
    def test_interrupted_pair_publication_fails_closed(self):
        with patch('data_manager.atomic_json_write',side_effect=OSError('manifest disk failure')):
            with self.assertRaises(OSError):write_snapshot(frame(200.),'M15',self.root)
        with self.assertRaises(ValueError):load_snapshot(self.root,'M15')
        write_snapshot(frame(200.),'M15',self.root)
        self.assertEqual(float(load_snapshot(self.root,'M15')['Close'].iloc[0]),201.)
    def test_snapshot_lock_failure_does_not_publish(self):
        before=(self.root/'M15.csv').read_bytes()
        with patch('data_manager.process_file_lock',side_effect=OSError('lock unavailable')):
            with self.assertRaises(OSError):write_snapshot(frame(200.),'M15',self.root)
        self.assertEqual((self.root/'M15.csv').read_bytes(),before)
    def test_loader_lock_failure_propagates(self):
        with patch('data_manager.process_file_lock',side_effect=OSError('lock unavailable')):
            with self.assertRaises(OSError):load_snapshot(self.root,'M15')
    def test_valid_snapshot_without_volume_supported(self):
        write_snapshot(frame().drop(columns=['Volume']),'M15',self.root)
        self.assertEqual(len(load_snapshot(self.root,'M15')),4)
    def test_string_ohlc_direct_frame_not_usable(self):
        data=frame().astype(object);data.iloc[0,0]='100'
        with self.assertRaises(ValueError):assert_usable(inspect_quality(data,'M15'))

class AuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'events'
        self.log=AuditLogger(self.path);self.log.write('one',{'value':1})
    def rehash(self,**updates):
        d=json.loads(self.path.read_text());d.update(updates)
        d.pop('event_hash');d['event_hash']=hashlib.sha256(json.dumps(d,sort_keys=True,default=str,allow_nan=False).encode()).hexdigest()
        self.path.write_text(json.dumps(d)+'\n')
    def test_oversized_payload_rejected_before_append(self):
        before=self.path.read_bytes()
        with self.assertRaises(ValueError):self.log.write('bad',{'value':10**400})
        self.assertEqual(self.path.read_bytes(),before)
    def test_numeric_nested_keys_canonicalized_before_hash(self):
        self.log.write('two',{'nested':{2:'two',10:'ten'}})
        self.assertTrue(self.log.verify_chain()['ok'])
    def test_duplicate_serialized_payload_keys_rejected(self):
        before=self.path.read_bytes()
        with self.assertRaises(ValueError):self.log.write('bad',{'nested':{1:'a','1':'b'}})
        self.assertEqual(self.path.read_bytes(),before)
    def test_unterminated_valid_tail_does_not_corrupt_next_append(self):
        self.path.write_bytes(self.path.read_bytes().rstrip(b'\n'));self.log.write('two',{})
        self.assertTrue(self.log.verify_chain()['ok']);self.assertEqual(len(self.log.load_verified()),2)
    def test_missing_chained_event_type_rejected(self):
        self.rehash(event_type=None);self.assertFalse(AuditLogger(self.path).verify_chain()['ok'])
    def test_naive_chained_event_time_rejected(self):
        self.rehash(event_time_utc='2025-01-01T00:00:00');self.assertFalse(AuditLogger(self.path).verify_chain()['ok'])
    def test_invalid_chained_rule_version_rejected(self):
        self.rehash(rule_version=False);self.assertFalse(AuditLogger(self.path).verify_chain()['ok'])
    def test_invalid_writer_rule_version_rejected(self):
        with self.assertRaises(ValueError):AuditLogger(self.path,rule_version=False)
    def test_mutated_writer_rule_version_rejected_before_append(self):
        before=self.path.read_bytes();self.log.rule_version=False
        with self.assertRaises(ValueError):self.log.write('bad',{})
        self.assertEqual(self.path.read_bytes(),before)
    def test_known_head_deletion_is_not_verified_empty_history(self):
        self.path.unlink();self.assertFalse(self.log.verify_chain()['ok'])
    def test_known_head_rollback_cannot_be_loaded_as_verified(self):
        first=self.path.read_text();self.log.write('two',{});self.path.write_text(first)
        with self.assertRaises(ValueError):self.log.load_verified()

    def test_legacy_prefix_preserved_when_chain_begins(self):
        self.path.write_text('{"legacy":1}')
        fresh=AuditLogger(self.path);fresh.write('start',{})
        r=fresh.verify_chain();self.assertTrue(r['ok']);self.assertEqual(r['legacy'],1);self.assertEqual(r['checked'],1)
    def test_another_cooperating_writer_can_extend_known_head(self):
        AuditLogger(self.path).write('other',{})
        self.assertTrue(self.log.verify_chain()['ok']);self.assertEqual(len(self.log.load_verified()),2)
    def test_datetime_payload_serialization_remains_supported(self):
        from datetime import datetime,timezone
        self.log.write('datetime',{'payload_timestamp':datetime.now(timezone.utc)})
        self.assertTrue(self.log.verify_chain()['ok'])
    def test_fresh_empty_audit_has_no_fabricated_records(self):
        p=self.path.parent/'new';r=AuditLogger(p).verify_chain()
        self.assertTrue(r['ok']);self.assertEqual(r['checked'],0);self.assertFalse(p.exists())

class IntegrityTests(unittest.TestCase):
    def test_empty_manifest_not_success(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'MANIFEST_SHA256.txt';p.write_text(' \n\n');self.assertFalse(verify_manifest(td)['ok'])
    def test_manifest_decode_error_is_reported_not_raised(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td)/'MANIFEST_SHA256.txt').write_bytes(b'\xff')
            self.assertFalse(verify_manifest(td)['ok'])
    def test_file_read_failure_is_reported_not_raised(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);(root/'a').write_text('a');(root/'MANIFEST_SHA256.txt').write_text(hashlib.sha256(b'a').hexdigest()+'  a\n')
            with patch.object(Path,'read_bytes',side_effect=OSError('read failure')):self.assertFalse(verify_manifest(td)['ok'])
    def test_sqlite_disappearance_does_not_recreate_database(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'missing.db'
            with patch.object(Path,'exists',return_value=True):r=verify_sqlite(p)
            self.assertFalse(r['ok']);self.assertFalse(p.exists())

    def test_valid_sqlite_with_uri_sensitive_filename(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'scan ? ü.db'
            with closing(sqlite3.connect(p)) as conn, conn:conn.execute('CREATE TABLE sample (x INTEGER)')
            before=p.read_bytes();self.assertTrue(verify_sqlite(p)['ok']);self.assertEqual(p.read_bytes(),before)
    def test_valid_manifest_passes_and_reports_count(self):
        with tempfile.TemporaryDirectory() as td:
            r=Path(td);(r/'a').write_bytes(b'a');(r/'MANIFEST_SHA256.txt').write_text(hashlib.sha256(b'a').hexdigest()+'  a\n')
            self.assertEqual(verify_manifest(r),{'ok':True,'checked':1})
