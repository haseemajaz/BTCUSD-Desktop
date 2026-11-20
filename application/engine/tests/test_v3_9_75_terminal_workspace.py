"""Execute exact packaged workspace functions against adversarial saved data."""
import json,shutil,subprocess,unittest
from pathlib import Path

@unittest.skipUnless(shutil.which('node'),'Node required for terminal workspace contract')
class WorkspaceContractTests(unittest.TestCase):
 def test_packaged_workspace_and_anchor_contract(self):
  root=Path(__file__).resolve().parents[1]
  result=subprocess.run(['node',str(root/'tests/terminal_workspace_contract.cjs')],cwd=root,capture_output=True,text=True,timeout=15)
  self.assertEqual(result.returncode,0,result.stderr)
  report=json.loads(result.stdout);self.assertTrue(report['allPassed']);self.assertGreaterEqual(report['assertions'],50)

class ReadinessFixtureClockTests(unittest.TestCase):
 def test_delayed_suite_start_does_not_expire_fresh_api_fixtures(self):
  import importlib.util,sys
  from datetime import datetime,timezone,timedelta
  path=Path(__file__).with_name('test_v3_9_72_readiness.py')
  name='_v75_delayed_readiness_fixture'
  spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec)
  sys.modules[name]=module
  try:
   spec.loader.exec_module(module)
   module.NOW=datetime.now(timezone.utc)-timedelta(hours=1)
   for method in ['test_explicit_true_exports_exact_checked_snapshot','test_legacy_snapshot_without_flag_still_exports','test_valid_packet_fields_survive_annotation','test_explicit_ready_does_not_override_stale_timestamp']:
    result=unittest.TestResult();module.PublicationReadinessTests(method).run(result)
    self.assertEqual(result.errors,[]);self.assertEqual(result.failures,[],method)
   self.assertLess(module.NOW,datetime.now(timezone.utc)-timedelta(minutes=59))
  finally:sys.modules.pop(name,None)
