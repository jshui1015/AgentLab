import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from src.application import deployments as d, runs


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.patch = patch.object(runs, 'get_run_workspace', return_value=self.root)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_not_verified_is_rejected(self):
        with patch.object(runs, 'read_run_checkpoint', return_value={}), patch.object(runs, 'get_run_status', return_value={'status':'FAILED'}), patch.object(d, '_docker') as docker:
            with self.assertRaises(ValueError):d.start('test')
            docker.assert_not_called()

    def test_non_application_is_not_executed(self):
        (self.root/'report.md').write_text('report')
        with patch.object(runs, 'read_run_checkpoint', return_value={'metadata':{'task':{'output_files':['report.md']}}}), patch.object(runs, 'get_run_status', return_value={'status':'SUCCEEDED'}), patch.object(d, '_docker') as docker:
            self.assertEqual(d.start('test')['status'],'NOT_APPLICABLE')
            docker.assert_not_called()

    def test_template_not_served_as_static(self):
        (self.root/'index.html').write_text('{% extends "base.html" %}')
        self.assertIsNone(d._entry(self.root,['index.html']))

    def test_published_path_escape_rejected(self):
        with patch.object(runs, 'read_run_checkpoint', return_value={'metadata':{'task':{'output_files':['../secret.py']}}}), patch.object(runs, 'get_run_status', return_value={'status':'SUCCEEDED'}):
            with self.assertRaises(ValueError):d.start('test')

    def test_missing_engine_is_explicit_deployment_failure(self):
        (self.root/'index.html').write_text('<h1>Ready</h1>')
        with patch.object(runs, 'read_run_checkpoint', return_value={'metadata':{'task':{'output_files':['index.html']}}}), patch.object(runs, 'get_run_status', return_value={'status':'SUCCEEDED'}), patch.object(d, '_docker', side_effect=OSError('Docker unavailable')):
            state=d.start('test')
            self.assertEqual(state['status'],'FAILED')
            self.assertIn('Docker unavailable',state['error'])

    def test_status_detects_exited_container(self):
        _,directory=d._location('test')
        d._save(directory,{'status':'RUNNING','container':'test','url':'http://127.0.0.1:1/'})
        with patch.object(d,'_docker',return_value='false'):
            self.assertEqual(d.status('test')['status'],'STOPPED')
            self.assertIsNone(d.status('test')['url'])

    def test_stop_checks_container_owner(self):
        _,directory=d._location('test')
        d._save(directory,{'status':'STOPPED','container':'other'})
        with patch.object(d,'_docker',return_value='someone-else'):
            with self.assertRaises(ValueError):d.stop('test')

    def test_restored_state_survives_process_boundary(self):
        _,directory=d._location('test')
        d._save(directory,{'status':'STOPPED','digest':'frozen'})
        self.assertEqual(d.status('test')['digest'],'frozen')

class AutomaticDeliveryTests(unittest.TestCase):
    setUp = DeploymentTests.setUp
    def test_httpserver_entry_and_bootstrap(self):
        (self.root/'server.py').write_text('from http.server import ThreadingHTTPServer\n')
        self.assertEqual(d._application(self.root,['server.py']), ('python_http','server.py'))
        source=d._bootstrap('python_http','server.py')
        compile(source, '<bootstrap>', 'exec')
        self.assertIn("('0.0.0.0',8080)", source)
        self.assertIn("run_name='__main__'",source)

    def test_static_template_tokens_not_served(self):
        (self.root/'index.html').write_text('<p>{{ message }}</p>')
        self.assertIsNone(d._entry(self.root,['index.html']))

    def test_starting_is_persisted_before_background_worker_and_only_one_is_scheduled(self):
        d._inflight.discard('test')
        self.addCleanup(d._inflight.discard,'test')
        with patch.object(runs,'get_run_status',return_value={'status':'SUCCEEDED'}), \
             patch.object(d.threading,'Thread') as thread, patch.dict(d.os.environ,{'AGENTLAB_AUTO_DEPLOY':'1'}):
            self.assertEqual(d.automatic('test')['status'],'STARTING')
            self.assertEqual(d.status('test')['status'],'STARTING')
            d.automatic('test')
            self.assertEqual(thread.call_count,1)

    def test_stop_failed_or_current_unsupported_is_not_automatically_retried(self):
        _,directory=d._location('test')
        for status in ('STOPPED','FAILED','NOT_APPLICABLE'):
            d._save(directory, {'status':status,'adapter_version':d.ADAPTER_VERSION})
            with patch.object(d.threading,'Thread') as thread:
                self.assertEqual(d.automatic('test')['status'],status)
                thread.assert_not_called()

    def test_disabled_auto_delivery_and_unverified_runs_never_start(self):
        with patch.object(d.threading,'Thread') as thread, \
             patch.object(runs,'get_run_status',return_value={'status':'FAILED'}):
            self.assertEqual(d.automatic('test')['status'],'NOT_DEPLOYED')
            with patch.dict(d.os.environ,{'AGENTLAB_AUTO_DEPLOY':'0'}):
                d.automatic('test')
            thread.assert_not_called()

    def test_successful_completion_automatically_attempts_delivery_for_server_py(self):
        result={'status':'SUCCEEDED','run_id':'test','output_files':['server.py']}
        with patch.object(d,'start',return_value={'status':'RUNNING','url':'http://127.0.0.1:1/'}) as start, \
             patch.dict(d.os.environ,{'AGENTLAB_AUTO_DEPLOY':'1'}):
            self.assertIn('deployment',runs._report_group_run(result))
            start.assert_called_once_with('test')

    def test_failed_completion_never_attempts_delivery(self):
        with patch.object(d,'start') as start:
            runs._report_group_run({'status':'FAILED','run_id':'test'})
            start.assert_not_called()

if __name__=='__main__':unittest.main()
