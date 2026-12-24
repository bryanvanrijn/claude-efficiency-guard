from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import control
import guard
import qa
import setup_guard


class QATests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.project = self.root / 'repo'
        self.project.mkdir()
        self.base = self.root / 'efficiency'
        self.base.mkdir()
        self.command('init', '-q')
        self.command('config', 'user.email', 'test@example.invalid')
        self.command('config', 'user.name', 'Test')
        self.file = self.project / 'app.py'
        self.file.write_text('value = 1\n')
        self.command('add', '.')
        self.command('commit', '-qm', 'fixture')

    def command(self, *args):
        return subprocess.run(['git', *args], cwd=self.project, check=True, capture_output=True)

    def event(self, event, **extra):
        return {'hook_event_name': event, 'session_id': 'parent', 'cwd': str(self.project), **extra}

    def begin(self):
        return qa.begin(self.base, self.project, 'parent', ['Full behavior', 'Meaningful tests'])

    def start_review(self, agent='reviewer'):
        qa.hook(self.event('SubagentStart', agent_type=qa.REVIEWER, agent_id=agent), self.base)

    def review(self, **changes):
        state = qa.status(self.base, self.project, 'parent')
        report = {'task_id': state['id'], 'verdict': 'pass', 'scope_complete': True,
                  'requirements': [{'id': r['id'], 'status': 'pass', 'evidence': 'app.py:1, independent check'} for r in state['requirements']],
                  'checks': [{'command': 'python -m unittest', 'result': 'pass', 'evidence': '2 checks passed'}], 'findings': []}
        report.update(changes)
        qa.hook(self.event('SubagentStop', agent_type=qa.REVIEWER, agent_id='reviewer',
                           last_assistant_message=json.dumps(report)), self.base)

    def test_only_observed_independent_review_can_approve(self):
        self.begin()
        self.review()  # a report without a start observation is not approval
        self.assertEqual(qa.status(self.base, self.project, 'parent')['status'], 'blocked')
        self.start_review()
        self.review()
        self.assertEqual(qa.status(self.base, self.project, 'parent')['status'], 'passed')
        self.assertIsNone(qa.hook(self.event('Stop'), self.base))

    def test_missing_coverage_findings_failures_and_unknowns_never_pass(self):
        self.begin()
        for change in ({'scope_complete': False}, {'findings': [{'problem': 'stub'}]},
                       {'requirements': []}, {'verdict': 'blocked'}, {'checks': []},
                       {'checks': [{'command': 'tests', 'result': 'unknown', 'evidence': 'not run'}]}):
            self.start_review()
            self.review(**change)
            self.assertEqual(qa.status(self.base, self.project, 'parent')['status'], 'blocked')

    def test_code_changes_during_and_after_review_invalidate(self):
        self.begin()
        self.start_review()
        self.file.write_text('value = 2\n')
        self.review()
        self.assertEqual(qa.status(self.base, self.project, 'parent')['status'], 'blocked')
        self.start_review()
        self.review()
        self.assertEqual(qa.status(self.base, self.project, 'parent')['status'], 'passed')
        self.file.write_text('value = 3\n')
        self.assertEqual(qa.status(self.base, self.project, 'parent')['status'], 'stale')
        self.assertEqual(qa.hook(self.event('Stop'), self.base)['decision'], 'block')

    def test_reverted_edit_still_requires_fresh_review(self):
        self.begin()
        self.start_review()
        self.review()
        qa.hook(self.event('PreToolUse', tool_name='Edit', tool_input={'file_path': str(self.file)}), self.base)
        self.assertEqual(qa.status(self.base, self.project, 'parent')['status'], 'pending')

    def test_scope_cannot_be_silently_replaced(self):
        self.begin()
        with self.assertRaises(ValueError):
            qa.begin(self.base, self.project, 'parent', ['Only tests'])
        self.start_review()
        qa.amend(self.base, self.project, 'parent', ['Visual icon'])
        self.review()
        self.assertEqual(qa.status(self.base, self.project, 'parent')['status'], 'blocked')

    def test_begin_cannot_launder_a_stale_approval(self):
        self.begin()
        self.start_review()
        self.review()
        self.file.write_text('value = "unfinished change"\n')
        with self.assertRaises(ValueError):
            qa.begin(self.base, self.project, 'parent', ['New smaller task'])

    def test_stop_continuation_is_bounded_but_state_remains_pending(self):
        self.begin()
        self.assertEqual(qa.hook(self.event('Stop'), self.base)['decision'], 'block')
        self.assertIsNone(qa.hook(self.event('Stop', stop_hook_active=True), self.base))
        self.assertIsNone(qa.hook(self.event('Stop'), self.base))
        self.assertEqual(qa.status(self.base, self.project, 'parent')['status'], 'pending')

    def test_ordinary_chat_does_not_require_qa(self):
        qa.hook(self.event('SessionStart'), self.base)
        self.assertIsNone(qa.hook(self.event('Stop'), self.base))

    def test_unregistered_shell_edit_requires_requirements_and_review(self):
        qa.hook(self.event('PreToolUse', tool_name='Bash'), self.base)
        self.file.write_text('value = 5\n')
        qa.hook(self.event('PostToolUse', tool_name='Bash'), self.base)
        self.assertEqual(qa.hook(self.event('Stop'), self.base)['decision'], 'block')
        self.start_review()
        self.review()
        self.assertEqual(qa.status(self.base, self.project, 'parent')['status'], 'blocked')
        self.begin()  # adoption supplies missing requirements, it does not approve
        self.assertEqual(qa.status(self.base, self.project, 'parent')['status'], 'pending')

    def test_fingerprint_covers_staged_untracked_and_deleted_files(self):
        old = qa.fingerprint(self.project)
        self.file.write_text('value = 2\n')
        self.command('add', '.')
        staged = qa.fingerprint(self.project)
        self.assertNotEqual(old, staged)
        other = self.project / 'extra.py'
        other.write_text('unfinished = True\n')
        untracked = qa.fingerprint(self.project)
        self.assertNotEqual(staged, untracked)
        other.unlink()
        self.file.unlink()
        self.assertNotEqual(staged, qa.fingerprint(self.project))

    def test_other_project_session_or_agent_cannot_approve(self):
        self.begin()
        self.start_review('different-agent')
        self.review()
        self.assertEqual(qa.status(self.base, self.project, 'parent')['status'], 'blocked')
        self.assertEqual(qa.status(self.base, self.project, 'other')['status'], 'idle')

    def test_unknown_snapshot_is_never_green(self):
        self.begin()
        self.start_review()
        self.review()
        with patch.object(qa, 'fingerprint', side_effect=ValueError('unavailable')):
            self.assertEqual(qa.status(self.base, self.project, 'parent')['status'], 'unavailable')
            qa.hook(self.event('Stop'), self.base)
        self.assertEqual(qa.status(self.base, self.project, 'parent')['status'], 'pending')

    def test_visual_status_is_truthful(self):
        data = {'session_id': 'parent', 'cwd': str(self.project)}
        self.assertIn('Guard ON', guard.handle(data, self.base, status=True))
        self.begin()
        self.assertIn('QA pending', guard.handle(data, self.base, status=True))
        self.start_review()
        self.review()
        self.assertIn('QA passed', guard.handle(data, self.base, status=True))
        self.file.write_text('value = 99\n')
        self.assertIn('QA stale', guard.handle(data, self.base, status=True))


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.settings = {'hooks': {'Stop': [{'hooks': [{'type': 'command', 'command': 'user-hook'}]}]},
                         'statusLine': {'type': 'command', 'command': 'my-status'}, 'permissions': {'deny': ['Read(.env)']}}
        (self.root / 'settings.json').write_text(json.dumps(self.settings))
        (self.root / 'CLAUDE.md').write_text('User rules\n')
        setup_guard.install(self.root)
        self.base = self.root / 'efficiency'

    def test_off_on_preserves_settings_history_and_custom_config(self):
        before = (self.root / 'settings.json').read_bytes()
        cfg = control.load_config(self.base)
        cfg['custom'] = {'keep': True}
        (self.base / 'config.json').write_text(json.dumps(cfg))
        history = self.base / 'qa-gate' / 'proof.txt'
        history.parent.mkdir()
        history.write_text('keep history')
        self.assertFalse(control.switch(self.base, False)['enabled'])
        self.assertFalse((self.root / 'skills' / 'claude-efficiency-guard').exists())
        self.assertFalse((self.root / 'agents' / 'efficiency-qa.md').exists())
        self.assertNotIn(qa.POLICY, (self.root / 'CLAUDE.md').read_text())
        self.assertEqual(before, (self.root / 'settings.json').read_bytes())
        self.assertTrue(control.switch(self.base, True)['enabled'])
        self.assertTrue((self.root / 'agents' / 'efficiency-qa.md').exists())
        self.assertIn(qa.POLICY, (self.root / 'CLAUDE.md').read_text())
        self.assertEqual(history.read_text(), 'keep history')
        self.assertEqual(control.load_config(self.base)['custom'], {'keep': True})

    def test_off_is_noop_for_all_hooks_and_keeps_visual_off(self):
        control.switch(self.base, False)
        before = sorted(str(p.relative_to(self.base)) for p in self.base.rglob('*'))
        with patch('resources.pre_tool', side_effect=AssertionError('admission must not run')), patch('qa.hook', side_effect=AssertionError('QA must not run')):
            for event in ('SessionStart', 'PreToolUse', 'PostToolUse', 'SubagentStart', 'SubagentStop', 'Stop', 'SessionEnd'):
                self.assertEqual(guard.handle({'session_id': 'test', 'hook_event_name': event}, self.base), '')
            self.assertIn('Guard OFF', guard.handle({'session_id': 'test'}, self.base, status=True))
        self.assertEqual(before, sorted(str(p.relative_to(self.base)) for p in self.base.rglob('*')))

    def test_idempotent_toggle_and_preservation_of_later_user_edits(self):
        control.switch(self.base, False)
        control.switch(self.base, False)
        with (self.root / 'CLAUDE.md').open('a') as stream:
            stream.write('\nMore user rules\n')
        control.switch(self.base, True)
        control.switch(self.base, True)
        self.assertIn('More user rules', (self.root / 'CLAUDE.md').read_text())

    def test_collision_and_modified_instruction_block_refuse_without_changes(self):
        control.switch(self.base, False)
        collision = self.root / 'agents' / 'efficiency-qa.md'
        collision.write_text('user-created replacement')
        config_before = (self.base / 'config.json').read_bytes()
        with self.assertRaises(ValueError):
            control.switch(self.base, True)
        self.assertEqual(config_before, (self.base / 'config.json').read_bytes())
        collision.unlink()
        control.switch(self.base, True)
        p = self.root / 'CLAUDE.md'
        p.write_text(p.read_text().replace(qa.POLICY, 'user customized policy'))
        with self.assertRaises(ValueError):
            control.switch(self.base, False)
        self.assertTrue(control.enabled(self.base))

    def test_uninstall_while_off_removes_only_owned_files(self):
        control.switch(self.base, False)
        setup_guard.uninstall(self.root)
        self.assertEqual(json.loads((self.root / 'settings.json').read_text()), self.settings)
        self.assertFalse((self.root / 'agents' / 'efficiency-qa.md').exists())
        self.assertNotIn(setup_guard.START, (self.root / 'CLAUDE.md').read_text())

    def test_installed_control_cli_and_statusline(self):
        script = self.base / 'control.py'
        for action, expected in (('off', False), ('status', False), ('on', True)):
            proc = subprocess.run([sys.executable, str(script), action, '--json'], text=True, capture_output=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)['enabled'], expected)
        data = {'session_id': 's', 'cwd': str(self.root)}
        proc = subprocess.run([sys.executable, str(self.base / 'guard.py'), '--status'],
                              input=json.dumps(data), text=True, capture_output=True, encoding='utf-8',
                              env={**__import__('os').environ, 'PYTHONIOENCODING': 'utf-8'})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('Guard ON', proc.stdout)

    def test_backup_names_are_unique_even_with_a_frozen_clock(self):
        with patch('time.time_ns', return_value=123):
            for value in (False, True, False, True):
                control.switch(self.base, value)
        self.assertEqual(len(list((self.root / 'efficiency-backups').glob('control-*'))), 4)

    def test_toggle_rollback_restores_files_after_instruction_write_failure(self):
        original = (self.base / 'config.json').read_bytes()
        real_atomic = control.atomic
        def fail_instruction(path, text):
            if path.name == 'CLAUDE.md':
                raise OSError('simulated unavailable instruction file')
            real_atomic(path, text)
        with patch.object(control, 'atomic', side_effect=fail_instruction):
            with self.assertRaises(OSError):
                control.switch(self.base, False)
        self.assertEqual((self.base / 'config.json').read_bytes(), original)
        self.assertTrue((self.root / 'agents' / 'efficiency-qa.md').exists())
        self.assertFalse((self.base / 'control.lock').exists())

    def test_upgrade_preserves_configuration_data_user_hooks_and_instructions(self):
        config = control.load_config(self.base)
        config['custom'] = 'retain'
        config['resource_guard']['build_slots'] = 7
        (self.base / 'config.json').write_text(json.dumps(config))
        history = self.base / 'quality' / 'sentinel'
        history.parent.mkdir()
        history.write_text('keep')
        setup_guard.upgrade(self.root)
        self.assertEqual(control.load_config(self.base)['custom'], 'retain')
        self.assertEqual(control.load_config(self.base)['resource_guard']['build_slots'], 7)
        self.assertEqual(history.read_text(), 'keep')
        settings = json.loads((self.root / 'settings.json').read_text())
        self.assertEqual(settings['statusLine'], self.settings['statusLine'])
        self.assertIn(self.settings['hooks']['Stop'][0], settings['hooks']['Stop'])
        self.assertEqual(settings['permissions'], self.settings['permissions'])
        self.assertTrue(control.switch(self.base, False)['enabled'] is False)

    def test_upgrade_refuses_modified_code_without_any_write(self):
        (self.base / 'guard.py').write_text('# user-modified code\n')
        before = (self.root / 'settings.json').read_bytes()
        with self.assertRaises(ValueError):
            setup_guard.upgrade(self.root)
        self.assertEqual((self.root / 'settings.json').read_bytes(), before)
        self.assertEqual((self.base / 'guard.py').read_text(), '# user-modified code\n')

    def test_upgrade_rollback_after_write_failure(self):
        before = {p: p.read_bytes() for p in (self.base / 'guard.py', self.base / 'config.json',
                  self.root / 'settings.json', self.root / 'CLAUDE.md', self.base / 'manifest.json')}
        real_atomic = setup_guard.atomic
        def fail_settings(path, text):
            if path.name == 'settings.json':
                raise OSError('simulated failure')
            real_atomic(path, text)
        with patch.object(setup_guard, 'atomic', side_effect=fail_settings):
            with self.assertRaises(OSError):
                setup_guard.upgrade(self.root)
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content)


if __name__ == '__main__':
    unittest.main()
