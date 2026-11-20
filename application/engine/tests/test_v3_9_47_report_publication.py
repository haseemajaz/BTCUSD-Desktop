"""Forward-demo report source preservation and input boundary tests."""
import contextlib
import csv
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import demo_report
from audit_log import AuditLogger

class ReportPublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.audit = self.root/'audit.jsonl'
        self.csv = self.root/'out.csv'; self.output = self.root/'report.json'
        self.key = AuditLogger(self.audit).write('signal_decision', {
            'side':'BUY', 'grade':'A', 'trade_plan':{'approved':True}, 'filter_context':{}})
        self.csv.write_text('event_hash,pnl_r\n'+self.key+',1\n')
    def cli(self, output=None, audit=None, outcomes=None):
        args=['demo_report', '--audit',str(audit or self.audit), '--outcomes',str(outcomes or self.csv), '--output',str(output or self.output)]
        with patch('sys.argv',args),contextlib.redirect_stdout(io.StringIO()):demo_report.main()
    def reject_destination(self, destination):
        before=(self.audit.read_bytes(),self.csv.read_bytes())
        with self.assertRaises(ValueError):self.cli(destination)
        self.assertEqual(before,(self.audit.read_bytes(),self.csv.read_bytes()))
    def test_output_cannot_replace_audit(self):self.reject_destination(self.audit)
    def test_output_cannot_replace_outcomes(self):self.reject_destination(self.csv)
    def test_output_cannot_replace_audit_lock(self):
        lock=Path(str(self.audit)+'.lock'); before=lock.read_bytes()
        self.reject_destination(lock); self.assertEqual(lock.read_bytes(),before)
    def test_relative_outcomes_follow_project_root_not_cwd(self):
        elsewhere=self.root/'elsewhere';elsewhere.mkdir();cwd=os.getcwd()
        try:
            os.chdir(elsewhere)
            with patch('runtime_utils.PROJECT_DIR',self.root):
                report=demo_report.build_report('audit.jsonl','out.csv')
            self.assertEqual(report['completed_outcomes'],1)
        finally:os.chdir(cwd)
    def test_unterminated_quoted_annotation_rejects(self):
        self.csv.write_text('event_hash,pnl_r,notes\n'+self.key+',1,"unterminated\n')
        with self.assertRaises(ValueError):demo_report.build_report(self.audit,self.csv)
    def test_text_after_closing_quote_rejects(self):
        self.csv.write_text('event_hash,pnl_r,notes\n'+self.key+',1,"note"extra\n')
        with self.assertRaises(ValueError):demo_report.build_report(self.audit,self.csv)
    def test_output_audit_symlink_alias_rejects(self):
        alias=self.root/'alias';alias.symlink_to(self.audit);self.reject_destination(alias)
    def test_output_outcomes_symlink_alias_rejects(self):
        alias=self.root/'alias';alias.symlink_to(self.csv);self.reject_destination(alias)
    def test_output_audit_hardlink_alias_rejects(self):
        alias=self.root/'alias';os.link(self.audit,alias);self.reject_destination(alias)
    def test_output_outcomes_hardlink_alias_rejects(self):
        alias=self.root/'alias';os.link(self.csv,alias);self.reject_destination(alias)
    def test_output_audit_lock_hardlink_alias_rejects(self):
        alias=self.root/'alias';os.link(str(self.audit)+'.lock',alias);self.reject_destination(alias)
    def test_normalized_dotdot_alias_rejects(self):
        (self.root/'sub').mkdir();self.reject_destination(self.root/'sub'/'..'/'audit.jsonl')
    def test_alias_for_absent_optional_outcomes_rejects(self):
        self.csv.unlink()
        with self.assertRaises(ValueError):self.cli(self.csv)
        self.assertFalse(self.csv.exists())
    def test_relative_cli_inputs_and_output_share_project_root(self):
        elsewhere=self.root/'elsewhere';elsewhere.mkdir();cwd=os.getcwd()
        try:
            os.chdir(elsewhere)
            with patch('runtime_utils.PROJECT_DIR',self.root):
                self.cli(output='report.json',audit='audit.jsonl',outcomes='out.csv')
            self.assertTrue(self.output.exists());self.assertFalse((elsewhere/'report.json').exists())
        finally:os.chdir(cwd)
    def test_valid_publish_preserves_sources(self):
        before=(self.audit.read_bytes(),self.csv.read_bytes());self.cli()
        self.assertEqual(before,(self.audit.read_bytes(),self.csv.read_bytes()))
        import json
        self.assertEqual(json.loads(self.output.read_text())['completed_outcomes'],1)
    def test_missing_audit_is_explicit_not_invented_evidence(self):
        absent=self.root/'absent';d=demo_report.build_report(absent,self.root/'no.csv')
        self.assertFalse(d['audit_file_present']);self.assertEqual(d['signals'],0)
    def test_existing_empty_audit_is_distinguished(self):
        empty=self.root/'empty';empty.touch();d=demo_report.build_report(empty,self.root/'no.csv')
        self.assertTrue(d['audit_file_present']);self.assertEqual(d['signals'],0)
    def test_valid_quoted_multiline_annotations_supported(self):
        with self.csv.open('w',newline='') as f:
            w=csv.writer(f);w.writerow(['event_hash','pnl_r','notes']);w.writerow([self.key,'1','comma, quote " and\nnewline'])
        self.assertEqual(demo_report.build_report(self.audit,self.csv)['completed_outcomes'],1)
    def test_malformed_csv_preserves_existing_report(self):
        self.output.write_text('previous report');self.csv.write_text('event_hash,pnl_r,notes\n'+self.key+',1,"bad\n')
        with self.assertRaises(ValueError):self.cli()
        self.assertEqual(self.output.read_text(),'previous report')
    def test_malformed_header_rejects(self):
        self.csv.write_text('event_hash,pnl_r,"notes\n'+self.key+',1,comment\n')
        with self.assertRaises(ValueError):demo_report.build_report(self.audit,self.csv)
    def test_injected_replace_failure_preserves_report_and_sources(self):
        self.output.write_text('previous report');before=(self.audit.read_bytes(),self.csv.read_bytes())
        with patch('runtime_utils.os.replace',side_effect=OSError('disk failure')):
            with self.assertRaises(OSError):self.cli()
        self.assertEqual(self.output.read_text(),'previous report');self.assertEqual(before,(self.audit.read_bytes(),self.csv.read_bytes()))
        self.assertEqual(list(self.root.glob('report.json.*.tmp')),[])
    def test_destination_rechecked_before_publication(self):
        alias=self.root/'alias';original=demo_report.build_report
        def retarget(*args):
            result=original(*args);alias.symlink_to(self.audit);return result
        with patch('demo_report.build_report',side_effect=retarget):self.reject_destination(alias)
    def test_corrupt_audit_does_not_replace_report(self):
        self.output.write_text('previous report');self.audit.write_text('corrupt\n')
        with self.assertRaises(ValueError):self.cli()
        self.assertEqual(self.output.read_text(),'previous report')
    def test_empty_quoted_annotation_supported(self):
        self.csv.write_text('event_hash,pnl_r,notes\n'+self.key+',1,""\n')
        self.assertEqual(demo_report.build_report(self.audit,self.csv)['completed_outcomes'],1)
