import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from src.application import deployments as d,runs
from src.application.app_controls import append_delivery
from src.observability.timing import breakdown
from src.ui.polling import deployment_interval

class PerformanceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        p=patch.object(runs,'get_run_workspace',return_value=self.root);p.start();self.addCleanup(p.stop)
        _,self.directory=d._location('run')
        d._save(self.directory,{'status':'RUNNING','container':'owned','url':'http://127.0.0.1:1/'})

    def test_repeated_history_renders_never_inspect_docker(self):
        with patch.object(d,'_docker') as docker:
            for _ in range(100):self.assertIn('Feature entries',append_delivery('Done','run'))
            docker.assert_not_called()

    def test_monitor_cache_ttl_and_force_refresh(self):
        with patch.object(d,'_docker',return_value='true') as docker,patch.object(d.time,'monotonic',return_value=100):
            for _ in range(100):self.assertEqual(d.status('run')['status'],'RUNNING')
            self.assertEqual(docker.call_count,1)
            d.status('run',force=True);self.assertEqual(docker.call_count,2)
        with patch.object(d,'_docker',return_value='false') as docker,patch.object(d.time,'monotonic',return_value=116):
            self.assertEqual(d.status('run')['status'],'STOPPED');docker.assert_called_once()

    def test_saved_stop_invalidates_running_cache(self):
        with patch.object(d,'_docker',return_value='true'):
            d.status('run')
        d._save(self.directory,{'status':'STOPPED','url':None})
        self.assertEqual(d.status('run',inspect_container=False)['status'],'STOPPED')

    def test_cached_result_cannot_be_mutated_by_caller(self):
        with patch.object(d,'_docker',return_value='true'):
            state=d.status('run');state['status']='BROKEN'
            self.assertEqual(d.status('run')['status'],'RUNNING')

    def test_terminal_polling_keeps_live_services_visible(self):
        self.assertEqual(deployment_interval('RUNNING','NOT_DEPLOYED'),5)
        self.assertEqual(deployment_interval('SUCCEEDED','STARTING'),2)
        self.assertEqual(deployment_interval('SUCCEEDED','RUNNING'),30)
        for state in ('STOPPED','FAILED','NOT_APPLICABLE'):
            self.assertIsNone(deployment_interval('SUCCEEDED',state))

    def test_parallel_and_nested_calls_are_not_double_counted(self):
        rows=[{'kind':'generation','started_at':0,'ended_at':10},
              {'kind':'generation','started_at':5,'ended_at':15},
              {'kind':'tool','started_at':10,'ended_at':20},
              {'kind':'tool','started_at':20,'ended_at':None}]
        result=breakdown(rows,{'active_elapsed_seconds':25,'human_wait_elapsed_seconds':30,'total_elapsed_seconds':55})
        self.assertEqual(result['model_call_seconds_sum'],20)
        self.assertEqual(result['model_wall_seconds'],15)
        self.assertEqual(result['model_tool_overlap_seconds'],5)
        self.assertEqual(result['other_active_seconds_estimate'],5)
        self.assertEqual(result['unknown_duration_calls'],1)
