from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import quality


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.project = self.base/'project'

    def put(self, kind, event_id, subject='', at='2026-01-01T10:00:00Z', minutes=None, release='r1', project=None):
        return quality.record(self.base,project or self.project,release,event_id,kind,subject,at,minutes,'issue tracker or confirmed work log')

    def test_unknown_is_not_zero_and_read_has_no_side_effects(self):
        self.assertEqual(quality.reports(self.base,self.project),[])
        self.assertFalse((self.base/'quality').exists())
        self.put('finding','qa-1','BUG-1')
        row = quality.reports(self.base,self.project)[0]
        self.assertEqual(row['qa']['observed'],1)
        self.assertIsNone(row['escapes']['confirmed_value_through_cutoff'])
        self.assertIsNone(row['rework']['confirmed_value_through_cutoff'])

    def test_delivery_escape_rework_and_project_release_isolation(self):
        self.put('finding','qa-1','BUG-1')
        self.put('delivery','ship',at='2026-01-01T11:00:00Z')
        self.put('escape','escaped-1','BUG-2',at='2026-01-01T12:00:00Z')
        self.put('rework','work-1','BUG-1',at='2026-01-01T12:30:00Z',minutes=15)
        self.put('rework','work-2','BUG-2',at='2026-01-01T13:00:00Z',minutes=40)
        self.put('finding','qa-other','BUG-X',release='r2')
        self.put('finding','qa-other','BUG-Y',project=self.base/'other')
        rows = quality.reports(self.base,self.project)
        self.assertEqual(len(rows),2)
        r1 = next(r for r in rows if r['release']=='r1')
        self.assertEqual((r1['qa']['observed'],r1['escapes']['observed'],r1['rework']['observed']),(1,1,55))
        self.assertEqual(r1['rework']['observed_minutes_for_escaped_bugs'],40)
        self.assertEqual(r1['escapes']['events'][0]['subject'],'BUG-2')
        self.assertEqual(len(quality.reports(self.base)),3)

    def test_duplicate_replay_conflict_and_bug_deduplication(self):
        self.assertTrue(self.put('finding','qa-1','BUG-1')['created'])
        self.assertFalse(self.put('finding','qa-1','BUG-1')['created'])
        with self.assertRaises(ValueError):
            self.put('finding','qa-1','BUG-2')
        with self.assertRaises(ValueError):
            self.put('finding','qa-2','BUG-1')
        self.assertEqual(quality.reports(self.base)[0]['qa']['observed'],1)

    def test_observation_order_and_actual_minutes(self):
        with self.assertRaises(ValueError):
            self.put('escape','escaped','BUG-1')
        self.put('finding','qa','BUG-1')
        with self.assertRaises(ValueError):
            self.put('delivery','ship',at='2026-01-01T09:00:00Z')
        self.put('delivery','ship',at='2026-01-01T11:00:00Z')
        with self.assertRaises(ValueError):
            self.put('finding','late','BUG-2',at='2026-01-01T12:00:00Z')
        for minutes in (None,0,-1,1.5,True):
            with self.assertRaises(ValueError):
                self.put('rework','work','BUG-1',minutes=minutes)
        with self.assertRaises(ValueError):
            self.put('rework','unknown','BUG-UNKNOWN',minutes=5)

    def test_coverage_cutoff_zero_and_later_observations(self):
        self.put('delivery','ship',at='2026-01-01T09:00:00Z')
        self.put('coverage','confirmed','escapes',at='2026-01-01T10:00:00Z')
        self.put('escape','later','BUG-1',at='2026-01-01T11:00:00Z')
        result = quality.reports(self.base)[0]['escapes']
        self.assertEqual(result['confirmed_value_through_cutoff'],0)
        self.assertEqual(result['observed'],1)
        self.assertTrue(result['coverage_through'].startswith('2026-01-01T10:00:00'))
        self.assertIsNone(quality.reports(self.base)[0]['rework']['coverage_through'])

    def test_void_preserves_history_and_linked_data_integrity(self):
        self.put('finding','qa','BUG-1')
        self.put('rework','work','BUG-1',minutes=20)
        with self.assertRaises(ValueError):
            self.put('void','correction','qa',at='2026-01-01T11:00:00Z')
        self.put('void','void-work','work',at='2026-01-01T11:00:00Z')
        self.put('void','void-qa','qa',at='2026-01-01T11:00:00Z')
        result = quality.reports(self.base)[0]
        self.assertEqual(result['qa']['observed'],0)
        self.assertIsNone(result['qa']['confirmed_value_through_cutoff'])
        with self.assertRaises(ValueError):
            self.put('void','undo-void','void-qa',at='2026-01-01T12:00:00Z')

    def test_timezone_and_evidence_validation(self):
        with self.assertRaises(ValueError):
            self.put('finding','qa','BUG-1',at='2026-01-01T10:00:00')
        with self.assertRaises(ValueError):
            self.put('finding','qa','BUG-1',at='2999-01-01T10:00:00Z')
        with self.assertRaises(ValueError):
            quality.record(self.base,self.project,'r1','qa','finding','BUG-1',reference='')

    def test_cli_report_and_record(self):
        script = str(Path(quality.__file__))
        common = [sys.executable,script,'--data-dir',str(self.base)]
        add = subprocess.run(common+['record','--project',str(self.project),'--release','r1','--id','qa',
                             '--kind','finding','--subject','BUG-1','--reference','QA report 1'],capture_output=True,text=True)
        self.assertEqual(add.returncode,0,add.stderr)
        show = subprocess.run(common+['report','--all','--format','json'],capture_output=True,text=True)
        self.assertEqual(show.returncode,0,show.stderr)
        self.assertEqual(json.loads(show.stdout)[0]['qa']['observed'],1)
        rendered = quality.markdown(json.loads(show.stdout))
        self.assertIn('unknown',rendered)
        self.assertIn('BUG-1',rendered)

    def test_installer_includes_tool_and_uninstall_preserves_quality_history(self):
        import setup_guard
        home = self.base/'claude-config'
        home.mkdir()
        setup_guard.install(home)
        self.assertTrue((home/'efficiency/quality.py').is_file())
        self.assertTrue((home/'skills/claude-efficiency-guard/references/quality-measurement.md').is_file())
        quality.record(home/'efficiency',self.project,'r1','qa','finding','BUG-1',
                       at='2026-01-01T10:00:00Z',reference='QA report 1')
        setup_guard.uninstall(home)
        self.assertFalse((home/'efficiency/quality.py').exists())
        self.assertTrue((home/'efficiency/quality/quality.sqlite3').exists())
        self.assertEqual(quality.reports(home/'efficiency',self.project)[0]['qa']['observed'],1)


if __name__=='__main__':
    unittest.main()
