"""Damaged-path diagnostics; temporary files only, no broker or user history."""
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
import hashlib,io,json,sqlite3,tempfile,unittest
import integrity_check as ic

def symlink(test, link, target, **kwargs):
    try:link.symlink_to(target, **kwargs)
    except (OSError,NotImplementedError) as exc:test.skipTest('Host does not permit symlink fixtures: '+str(exc))

class RuntimeDirectoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def test_missing_directory_is_compatible_empty_installation(self):
        p=self.root/'missing';self.assertEqual(ic.verify_runtime_json(p),{'ok':True,'checked':0,'failures':[]});self.assertFalse(p.exists())
    def test_empty_directory_is_valid(self):
        self.assertEqual(ic.verify_runtime_json(self.root),{'ok':True,'checked':0,'failures':[]})
    def test_regular_file_cannot_be_verified_as_empty_directory(self):
        p=self.root/'data';p.write_bytes(b'preserve');r=ic.verify_runtime_json(p);self.assertFalse(r['ok']);self.assertEqual(r['checked'],0);self.assertIn('not a directory',r['failures'][0]);self.assertEqual(p.read_bytes(),b'preserve')
    def test_broken_directory_symlink_is_not_missing_installation(self):
        p=self.root/'broken';symlink(self,p,self.root/'missing',target_is_directory=True);self.assertFalse(ic.verify_runtime_json(p)['ok']);self.assertTrue(p.is_symlink())
    def test_existing_directory_symlink_can_be_verified(self):
        p=self.root/'actual';p.mkdir();(p/'latest_one.json').write_text('{"x":0}');link=self.root/'link';symlink(self,link,p,target_is_directory=True);self.assertEqual(ic.verify_runtime_json(link),{'ok':True,'checked':1,'failures':[]})
    def test_enumeration_permission_error_is_failure(self):
        with patch.object(Path,'iterdir',side_effect=PermissionError('controlled enumeration denial')):
            r=ic.verify_runtime_json(self.root)
        self.assertFalse(r['ok']);self.assertEqual(r['checked'],0);self.assertIn('controlled enumeration denial',r['failures'][0])
    def test_disappearance_after_stat_is_not_optional_absence(self):
        with patch.object(Path,'iterdir',side_effect=FileNotFoundError('disappeared after stat')):r=ic.verify_runtime_json(self.root)
        self.assertFalse(r['ok']);self.assertIn('disappeared after stat',r['failures'][0])
    def test_mid_enumeration_failure_cannot_check_partial_snapshot(self):
        p=self.root/'latest_one.json';p.write_text('{}')
        def rows(*args):
            yield p
            raise OSError('controlled mid-enumeration failure')
        with patch.object(Path,'iterdir',rows):r=ic.verify_runtime_json(self.root)
        self.assertFalse(r['ok']);self.assertEqual(r['checked'],0);self.assertIn('mid-enumeration',r['failures'][0])
    def test_stat_access_failure_is_reported(self):
        with patch.object(Path,'stat',side_effect=PermissionError('controlled stat denial')):r=ic.verify_runtime_json(self.root)
        self.assertFalse(r['ok']);self.assertIn('controlled stat denial',r['failures'][0])
    def test_non_directory_parent_is_failure_not_absence(self):
        p=self.root/'file';p.write_text('original');self.assertFalse(ic.verify_runtime_json(p/'data')['ok'])
    def test_good_and_bad_runtime_files_are_both_checked_without_mutation(self):
        a=self.root/'latest_good.json';a.write_text('{"zero":0}');b=self.root/'latest_bad.json';b.write_text('{"bad":NaN}');ignored=self.root/'other.json';ignored.write_text('not JSON');before={p:p.read_bytes() for p in (a,b,ignored)}
        r=ic.verify_runtime_json(self.root);self.assertFalse(r['ok']);self.assertEqual(r['checked'],1);self.assertEqual(len(r['failures']),1);self.assertIn(b.name,r['failures'][0]);self.assertEqual({p:p.read_bytes() for p in before},before)
    def test_snapshot_disappearance_is_reported_per_file(self):
        (self.root/'latest_one.json').write_text('{}')
        with patch.object(ic,'strict_json_read',side_effect=FileNotFoundError('snapshot vanished')):r=ic.verify_runtime_json(self.root)
        self.assertFalse(r['ok']);self.assertIn('snapshot vanished',r['failures'][0])
    def test_directory_named_like_snapshot_is_failure(self):
        (self.root/'latest_fake.json').mkdir();self.assertFalse(ic.verify_runtime_json(self.root)['ok'])
    def test_bad_utf8_is_reported_without_aborting_other_files(self):
        (self.root/'latest_bad.json').write_bytes(b'\xff');(self.root/'latest_ok.json').write_text('{}');r=ic.verify_runtime_json(self.root);self.assertFalse(r['ok']);self.assertEqual(r['checked'],1)

class SQLitePathTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def test_genuinely_missing_database_is_skipped_without_creation(self):
        p=self.root/'missing.db';r=ic.verify_sqlite(p);self.assertTrue(r['ok']);self.assertTrue(r['skipped']);self.assertFalse(p.exists())
    def test_dangling_database_symlink_is_failure(self):
        p=self.root/'broken.db';symlink(self,p,self.root/'absent.db');r=ic.verify_sqlite(p);self.assertFalse(r['ok']);self.assertNotIn('skipped',r);self.assertFalse((self.root/'absent.db').exists())
    def test_database_directory_is_failure(self):
        self.assertFalse(ic.verify_sqlite(self.root)['ok'])
    def test_database_obstructed_parent_is_failure(self):
        p=self.root/'data';p.write_text('preserve');r=ic.verify_sqlite(p/'scanner.db');self.assertFalse(r['ok']);self.assertNotIn('skipped',r);self.assertEqual(p.read_text(),'preserve')
    def test_stat_failure_is_structured(self):
        with patch.object(Path,'exists',side_effect=PermissionError('controlled database denial')):r=ic.verify_sqlite(self.root/'a.db')
        self.assertFalse(r['ok']);self.assertIn('controlled database denial',r['error'])
    def test_corrupt_database_is_failure_without_repair(self):
        p=self.root/'a.db';p.write_bytes(b'not sqlite');r=ic.verify_sqlite(p);self.assertFalse(r['ok']);self.assertEqual(p.read_bytes(),b'not sqlite')
    def test_valid_database_and_existing_link_remain_read_only(self):
        p=self.root/'scan ? ü.db'
        with closing(sqlite3.connect(p)) as c,c:c.execute('CREATE TABLE t (n INTEGER)')
        before=p.read_bytes();link=self.root/'alias.db';symlink(self,link,p)
        for target in (p,link):self.assertTrue(ic.verify_sqlite(target)['ok'])
        self.assertEqual(p.read_bytes(),before);self.assertEqual({x.name for x in self.root.iterdir()},{p.name,link.name})
    def test_disappearance_after_exists_does_not_recreate_database(self):
        p=self.root/'not-created.db'
        with patch.object(Path,'exists',return_value=True):r=ic.verify_sqlite(p)
        self.assertFalse(r['ok']);self.assertFalse(p.exists())

class FullDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def manifest(self):
        (self.root/'a').write_bytes(b'a');(self.root/'MANIFEST_SHA256.txt').write_text(hashlib.sha256(b'a').hexdigest()+'  a\n')
    def test_obstructed_data_path_returns_all_failed_runtime_checks(self):
        self.manifest();p=self.root/'data';p.write_text('preserve');r=ic.run_all(self.root);self.assertFalse(r['ok']);self.assertEqual(len(r['checks']),5);self.assertTrue(r['checks']['release_manifest']['ok'])
        for key in ('scanner_database','research_ledger','runtime_json','audit_chain'):self.assertFalse(r['checks'][key]['ok'],key)
        self.assertEqual(p.read_text(),'preserve')
    def test_expected_audit_initialization_error_does_not_abort_checks(self):
        self.manifest()
        with patch.object(ic,'AuditLogger',side_effect=PermissionError('controlled audit initialization failure')):r=ic.run_all(self.root)
        self.assertFalse(r['ok']);self.assertEqual(len(r['checks']),5);self.assertIn('controlled audit initialization failure',r['checks']['audit_chain']['error']);self.assertTrue(r['checks']['runtime_json']['ok'])
    def test_one_expected_manifest_failure_does_not_skip_other_checks(self):
        with patch.object(ic,'verify_manifest',side_effect=OSError('controlled manifest failure')):r=ic.run_all(self.root)
        self.assertFalse(r['ok']);self.assertEqual(len(r['checks']),5);self.assertFalse(r['checks']['release_manifest']['ok']);self.assertTrue(r['checks']['scanner_database']['ok'])
    def test_full_valid_installation_and_strict_audit_chain(self):
        self.manifest();r=ic.run_all(self.root);self.assertTrue(r['ok']);self.assertEqual(len(r['checks']),5);self.assertEqual(r['checks']['audit_chain']['checked'],0)
        log=ic.AuditLogger(self.root/'data/audit_events.jsonl');log.write('probe',{'zero':0});self.assertTrue(ic.run_all(self.root)['ok']);p=self.root/'data/audit_events.jsonl';before=p.read_bytes();self.assertEqual(ic.run_all(self.root)['checks']['audit_chain']['checked'],1);self.assertEqual(p.read_bytes(),before)
    def test_main_prints_all_checks_and_returns_failure(self):
        self.manifest();(self.root/'data').write_text('obstruction');real_run=ic.run_all
        with patch.object(ic,'run_all',side_effect=lambda:real_run(self.root)):
            with patch('sys.stdout',new_callable=io.StringIO) as out:code=ic.main()
        self.assertEqual(code,1)
        for name in ('release_manifest','scanner_database','research_ledger','runtime_json','audit_chain'):self.assertIn(name,out.getvalue())
        self.assertIn('FAIL  runtime_json',out.getvalue());self.assertIn('FAIL  audit_chain',out.getvalue())
    def test_main_success_exit_code_is_preserved(self):
        with patch.object(ic,'run_all',return_value={'ok':True,'checks':{'sample':{'ok':True}}}):
            with patch('sys.stdout',new_callable=io.StringIO):self.assertEqual(ic.main(),0)
    def test_interrupt_is_not_swallowed(self):
        with patch.object(ic,'verify_manifest',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):ic.run_all(self.root)
    def test_unexpected_code_failure_is_not_misrepresented_as_file_damage(self):
        with patch.object(ic,'verify_manifest',side_effect=RuntimeError('code bug')):
            with self.assertRaises(RuntimeError):ic.run_all(self.root)
