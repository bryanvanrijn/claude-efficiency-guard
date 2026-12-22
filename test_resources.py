from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import guard
import resources
from resource_providers import docker

GB=2**30
HOST={'total_bytes':32*GB,'available_bytes':24*GB,'cpu_percent':20}


class ResourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.cfg=dict(resources.DEFAULTS,enabled=True,providers=[{'name':'docker','options':{}}])
        (self.base/'config.json').write_text(json.dumps({'resource_guard':self.cfg}))

    def runner(self,args,cwd):
        if 'info' in args:
            return json.dumps({'ID':'test-engine','MemTotal':8*GB,'NCPU':8,'OSType':'linux'})
        if 'ps' in args:
            return ''
        if 'config' in args:
            return json.dumps({'services':{'app':{'mem_limit':'1g','cpus':1}}})
        raise AssertionError(args)

    def test_adapter_is_opt_in(self):
        (self.base/'config.json').write_text('{}')
        self.assertIsNone(resources.pre_tool({'tool_name':'Bash','tool_input':{'command':'docker run unsafe'}},self.base,
                                             sampler=lambda:HOST,runner=lambda *_:self.fail('Provider must not run')))
        self.assertFalse((self.base/'resource-state').exists())

    def test_shared_slots_allow_only_one_build_and_release_is_session_scoped(self):
        request=resources.Request(build_slots=1,memory_bytes=GB)
        resources.acquire(self.base,'one','project-a',request,self.cfg,HOST)
        resources.release(self.base,'one','wrong-session')
        with self.assertRaises(resources.ResourceBusy):
            resources.acquire(self.base,'two','project-b',request,self.cfg,HOST)
        resources.release(self.base,'one','project-a')
        resources.acquire(self.base,'two','project-b',request,self.cfg,HOST)
        resources.release(self.base,'two','project-b')

    def test_cpu_and_memory_pressure_do_not_acquire_slots(self):
        for sample in (dict(HOST,cpu_percent=95),dict(HOST,available_bytes=5*GB)):
            with self.assertRaises(resources.ResourceBusy):
                resources.acquire(self.base,'one','session',resources.Request(build_slots=1,memory_bytes=2*GB),self.cfg,sample)
        resources.acquire(self.base,'one','session',resources.Request(build_slots=1),self.cfg,HOST)
        resources.release(self.base,'one')

    def test_provider_pool_counts_other_reservations(self):
        first=resources.Request(startup_slots=1,memory_bytes=4*GB,pool='engine',memory_ceiling=6*GB)
        resources.acquire(self.base,'one','session1',first,self.cfg,HOST)
        second=resources.Request(build_slots=1,memory_bytes=3*GB,pool='engine',memory_ceiling=6*GB)
        with self.assertRaises(resources.ResourceBusy):
            resources.acquire(self.base,'two','session2',second,self.cfg,HOST)
        resources.release(self.base,'one')

    def test_racing_projects_cannot_overbook_slots(self):
        with resources.closing(resources.database(self.base)):
            pass
        def attempt(i):
            try:
                resources.acquire(self.base,str(i),'s'+str(i),resources.Request(build_slots=1),self.cfg,HOST)
                return True
            except resources.ResourceBusy:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(attempt,range(2)))
        self.assertEqual(sum(results),1)
        resources.release(self.base,'0');resources.release(self.base,'1')

    def test_docker_limits_and_engine_budget(self):
        with self.assertRaises(resources.ResourceBusy):
            docker.plan('docker run example','.',{},self.runner)
        planned=docker.plan('docker run --memory 1g --cpus 1 example','.',{},self.runner)
        self.assertEqual((planned.startup_slots,planned.memory_bytes),(1,GB))
        composed=docker.plan('docker compose up -d --no-build','.',{},self.runner)
        self.assertEqual(composed.memory_bytes,GB)
        with self.assertRaises(resources.ResourceBusy):
            docker.plan('docker run --memory 3g --cpus 1 example','.',{},self.runner)
        for raw in ('docker run example --memory 1g --cpus 1',
                    'docker run --memory 1g --memory 8g --cpus 1 example'):
            with self.assertRaises(resources.ResourceBusy):
                docker.plan(raw,'.',{},self.runner)
        self.assertFalse(docker.matches('docker stop build'))
        self.assertFalse(docker.matches('docker compose down run'))
        for raw in ('docker compose up -d','docker compose build','docker buildx build .'):
            with self.assertRaises(resources.ResourceBusy):
                docker.plan(raw,'.',{},self.runner)
        self.assertEqual(docker.plan('docker compose --parallel 1 build','.',{},self.runner).build_slots,1)

    def test_existing_unbounded_containers_are_not_modified(self):
        calls=[]
        def runner(args,cwd):
            calls.append(args)
            if 'ps' in args:return 'container1'
            if 'inspect' in args:return json.dumps({'memory':0,'nano_cpus':0,'quota':0,'period':0})
            return self.runner(args,cwd)
        with self.assertRaises(resources.ResourceBusy):
            docker.plan('docker build .','.',{},runner)
        self.assertFalse(any('stop' in call or 'update' in call or 'rm' in call for call in calls))

    def test_chains_background_and_unsafe_plugins_are_rejected(self):
        with self.assertRaises(resources.ResourceBusy):
            docker.plan('docker build . && docker run x','.',{},self.runner)
        event={'hook_event_name':'PreToolUse','session_id':'s','tool_use_id':'t','tool_name':'Bash',
               'tool_input':{'command':'docker build .','run_in_background':True}}
        with self.assertRaises(resources.ResourceBusy):
            resources.pre_tool(event,self.base,sampler=lambda:HOST,runner=self.runner)
        with self.assertRaises(ValueError):
            list(resources.providers({'providers':[{'name':'../../external'}]}))

    def test_hook_failure_blocks_managed_work_and_tool_failure_releases(self):
        event={'hook_event_name':'PreToolUse','session_id':'s','tool_use_id':'t','tool_name':'Bash',
               'tool_input':{'command':'docker build .'}}
        with patch.object(resources,'pre_tool',side_effect=resources.ResourceBusy('Busy: preserve QA.')):
            denied=json.loads(guard.handle(event,self.base))
            self.assertEqual(denied['hookSpecificOutput']['permissionDecision'],'deny')
        resources.acquire(self.base,'t','s',resources.Request(build_slots=1),self.cfg,HOST)
        guard.handle(dict(event,hook_event_name='PostToolUseFailure'),self.base)
        resources.acquire(self.base,'new','s2',resources.Request(build_slots=1),self.cfg,HOST)
        resources.release(self.base,'new')

    def test_custom_provider_is_loaded_without_core_changes(self):
        class Adapter:
            @staticmethod
            def matches(raw):return raw=='custom-build'
            @staticmethod
            def plan(raw,cwd,options,runner):return resources.Request(build_slots=1,label='custom build')
        with patch.object(resources,'providers',return_value=iter([(Adapter,{})])):
            out=resources.pre_tool({'tool_name':'Bash','session_id':'s','tool_use_id':'t',
                                    'tool_input':{'command':'custom-build'}},self.base,sampler=lambda:HOST)
            self.assertNotIn('permissionDecision',out['hookSpecificOutput'])
        resources.release(self.base,'t')

    def test_interruption_retains_reservation_until_confirmed_idle(self):
        resources.acquire(self.base,'t','s',resources.Request(build_slots=1),self.cfg,HOST)
        guard.handle({'hook_event_name':'PostToolUseFailure','tool_name':'Bash','tool_use_id':'t',
                      'session_id':'s','is_interrupt':True},self.base)
        with self.assertRaises(resources.ResourceBusy):
            resources.acquire(self.base,'new','other',resources.Request(build_slots=1),self.cfg,HOST)
        resources.release(self.base,'t')


if __name__=='__main__':
    unittest.main()
