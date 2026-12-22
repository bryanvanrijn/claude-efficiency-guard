import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
import guard
import setup_guard


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.base = self.root / 'efficiency'
        self.base.mkdir()

    def event(self, event, **kw):
        return {'session_id': 'a', 'cwd': str(self.root), 'hook_event_name': event, **kw}

    def test_read_advice_only_after_success_and_same_range(self):
        p = self.root / 'source.txt'
        p.write_text('hello')
        inp = {'file_path': str(p), 'limit': 10}
        pre = self.event('PreToolUse', tool_name='Read', tool_input=inp)
        self.assertEqual(guard.handle(pre, self.base), '')
        guard.handle(self.event('PostToolUse', tool_name='Read', tool_input=inp), self.base)
        result = json.loads(guard.handle(pre, self.base))
        self.assertNotIn('permissionDecision', result['hookSpecificOutput'])
        self.assertNotIn('decision', result)
        self.assertEqual(guard.handle(pre, self.base), '')  # bounded notices
        p.write_text('different-size')
        self.assertEqual(guard.handle(pre, self.base), '')

    def test_failed_or_external_test_not_called_success(self):
        d = self.event('PreToolUse', tool_name='Bash', tool_input={'command': 'pytest'})
        self.assertEqual(guard.handle(d, self.base), '')
        guard.handle(self.event('PostToolUse', tool_name='Bash', tool_input=d['tool_input']), self.base)
        result = guard.handle(d, self.base)
        self.assertIn('does not prove a test result', result)
        self.assertNotIn('permissionDecision', result)

    def test_sessions_isolated_and_concurrent(self):
        def run(i):
            d = self.event('SessionStart')
            d['session_id'] = str(i)
            return guard.handle(d, self.base)
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertTrue(all(pool.map(run, range(16))))

    def test_usage_snapshot_not_sum_and_unknown(self):
        data = {'session_id': 'a', 'cwd': str(self.root), 'context_window': {'total_input_tokens': 100, 'used_percentage': 80}}
        guard.handle(data, self.base, status=True)
        guard.handle(data, self.base, status=True)
        guard.handle(self.event('SessionEnd'), self.base)
        snap = json.loads(next((self.base / 'metrics').glob('*-snapshot.json')).read_text())
        self.assertEqual(snap['usage']['context_window']['total_input_tokens'], 100)
        self.assertIn('unknown', guard.handle({'session_id': 'b'}, self.base, status=True))

    def test_invalid_input_fails_open(self):
        p = subprocess.run([sys.executable, str(Path(guard.__file__))], input='invalid', capture_output=True, text=True)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(p.stdout, '')
        self.assertNotIn('invalid', p.stderr)

    def usage(self, pct, **extra):
        guard.handle({'session_id': 'a', 'cwd': str(self.root),
                      'context_window': {'used_percentage': pct}, **extra}, self.base, status=True)

    def test_high_context_mid_turn_requests_once_then_rearms(self):
        self.usage(80)
        post = self.event('PostToolUse', tool_name='Read', tool_input={})
        result = json.loads(guard.handle(post, self.base))
        self.assertIn('additionalContext', result['hookSpecificOutput'])
        self.assertNotIn('decision', result)
        self.assertEqual(guard.handle(post, self.base), '')
        self.assertEqual(json.loads(guard.handle(self.event('Stop'), self.base))['decision'], 'block')
        self.assertEqual(guard.handle(self.event('Stop'), self.base), '')
        self.usage(60)
        self.usage(80)
        self.assertTrue(guard.handle(post, self.base))

    def test_stop_continuation_is_bounded_and_no_clear_command(self):
        self.usage(80)
        first = json.loads(guard.handle(self.event('Stop'), self.base))
        self.assertEqual(first['decision'], 'block')
        self.assertEqual(guard.handle(self.event('Stop', stop_hook_active=True), self.base), '')
        self.assertEqual(guard.handle(self.event('Stop'), self.base), '')

    def test_active_stop_and_background_work_do_not_force_handover(self):
        self.usage(80)
        self.assertEqual(guard.handle(self.event('Stop', stop_hook_active=True), self.base), '')
        self.assertEqual(guard.handle(self.event('Stop', background_tasks=[{'status':'running'}]), self.base), '')
        self.assertTrue(guard.handle(self.event('PostToolUse'), self.base))

    def test_handover_not_lost_to_generic_notice_cap(self):
        (self.base / 'config.json').write_text(json.dumps({'max_notices_per_session':0}))
        self.usage(80)
        self.assertTrue(guard.handle(self.event('PostToolUse'), self.base))

    def test_project_and_freshness_isolation(self):
        self.usage(80, cwd=str(self.root / 'other-project'))
        self.assertEqual(guard.handle(self.event('PostToolUse'), self.base), '')
        self.usage(80)
        import sqlite3
        from unittest.mock import patch
        with patch.object(guard.time, 'time', return_value=time.time()+180):
            self.assertEqual(guard.handle(self.event('PostToolUse'), self.base), '')

    def test_boundary_and_ordinary_prompt_routing(self):
        self.assertTrue(guard.boundary('Next task: billing'))
        self.assertTrue(guard.boundary('[nieuwe-taak] Facturatie'))
        self.assertFalse(guard.boundary('How does a next task work?'))
        explicit = json.loads(guard.handle(self.event('UserPromptSubmit', prompt='Next task: billing'), self.base))
        ordinary = json.loads(guard.handle(self.event('UserPromptSubmit', prompt='Can you review the test again?'), self.base))
        self.assertNotIn('decision', explicit)
        self.assertNotIn('decision', ordinary)
        self.assertTrue((self.base / 'handover').is_dir())
        self.assertFalse(list((self.base / 'handover').glob('*.md')))  # model supplies content

    def test_auto_handover_disabled(self):
        (self.base / 'config.json').write_text('{"auto_handover":false}')
        self.usage(80)
        for event in ('PostToolUse', 'Stop', 'UserPromptSubmit'):
            self.assertEqual(guard.handle(self.event(event, prompt='Next task: billing'), self.base), '')

    def test_write_attempt_prevents_permission_retry(self):
        self.usage(80)
        guard.handle(self.event('PostToolUse'), self.base)
        path = self.base / 'handover' / (guard.key(str(self.root.resolve()))[:16]+'-'+guard.key('a')[:16]+'.md')
        guard.handle(self.event('PreToolUse', tool_name='Write', tool_input={'file_path':str(path)}), self.base)
        self.assertEqual(guard.handle(self.event('Stop'), self.base), '')

    def test_agent_threshold_protects_qa_without_role_classification(self):
        (self.base / 'config.json').write_text('{"agent_warning_count":0}')
        for tool in ('Agent', 'Task'):
            for role in ('QA', 'independent reviewer', 'unspecified custom role'):
                event = self.event('PreToolUse', tool_name=tool,
                                   tool_input={'description':role, 'subagent_type':role})
                event['session_id'] = tool + role
                output = json.loads(guard.handle(event, self.base))
                self.assertEqual(output, {'hookSpecificOutput': {
                    'hookEventName':'PreToolUse', 'additionalContext':guard.QA_POLICY}})

    def test_high_context_preserves_qa_even_when_notice_budget_exhausted(self):
        (self.base / 'config.json').write_text('{"max_notices_per_session":0}')
        self.usage(90)
        output = json.loads(guard.handle(self.event('PostToolUse'), self.base))
        self.assertIn(guard.QA_POLICY, output['hookSpecificOutput']['additionalContext'])
        self.assertNotIn('decision', output)


class InstallTests(unittest.TestCase):
    def test_roundtrip_preserves_user_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings = {'permissions': {'deny': ['Read(.env)']}, 'hooks': {'Stop': [{'hooks': [{'type': 'command', 'command': 'user-hook'}]}]}, 'statusLine': {'type': 'command', 'command': 'user-status'}}
            (root / 'settings.json').write_text(json.dumps(settings))
            (root / 'CLAUDE.md').write_text('My instructions\n')
            setup_guard.install(root)
            changed = setup_guard.load(root / 'settings.json')
            changed['later'] = True
            (root / 'settings.json').write_text(json.dumps(changed))
            (root / 'efficiency' / 'config.json').write_text('{"custom":true}')
            with self.assertRaises(ValueError):
                setup_guard.install(root)
            setup_guard.uninstall(root)
            after = setup_guard.load(root / 'settings.json')
            self.assertEqual(after['hooks'], settings['hooks'])
            self.assertEqual(after['statusLine'], settings['statusLine'])
            self.assertTrue(after['later'])
            self.assertTrue((root / 'efficiency' / 'config.json').exists())
            self.assertIn('My instructions', (root / 'CLAUDE.md').read_text())
            self.assertNotIn(setup_guard.START, (root / 'CLAUDE.md').read_text())

    def test_status_collision_no_mutations(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            p = root / 'settings.json'
            original = '{"statusLine":{"command":"mine"}}'
            p.write_text(original)
            with self.assertRaises(ValueError):
                setup_guard.install(root, status=True)
            self.assertEqual(p.read_text(), original)
            self.assertFalse((root / 'efficiency').exists())


if __name__ == '__main__':
    unittest.main()
