import json,os,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch
from src.application import runs,deployments
from src.orchestration.checkpoints import CheckpointStore

class PreparingStateTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name);self.run='a'*32;self.work=self.root/'runs'/self.run;self.work.mkdir(parents=True);self.patch=patch.object(runs,'PROJECT_ROOT',self.root);self.patch.start();self.addCleanup(self.patch.stop)
 def test_allocated_empty_checkpoint_is_typed_preparation(self):
  CheckpointStore(self.work/'checkpoint.sqlite')
  with self.assertRaises(runs.RunPreparing):runs.get_run_status(self.run)
 def test_corrupt_checkpoint_still_raises_real_error(self):
  (self.work/'checkpoint.sqlite').write_bytes(b'not sqlite')
  with self.assertRaises(ValueError) as caught:runs.get_run_status(self.run)
  self.assertNotIsInstance(caught.exception,runs.RunPreparing)
 def test_persisted_planning_failure_is_not_preparation(self):
  CheckpointStore(self.work/'checkpoint.sqlite')
  (self.work/'graph.json').write_text(json.dumps({'task_id':self.run,'status':'FAILED','subtasks':[],'results':{},'events':[],'revision_count':0,'error':'planning failed'}))
  self.assertEqual(runs.get_run_status(self.run)['status'],'FAILED')
 def test_automatic_deployment_waits_without_docker_or_start(self):
  CheckpointStore(self.work/'checkpoint.sqlite')
  with patch.object(deployments,'_docker') as docker,patch.object(deployments,'start') as start,patch.dict(os.environ,{'AGENTLAB_AUTO_DEPLOY':'1'}):
   self.assertEqual(deployments.automatic(self.run),{'status':'PREPARING'});docker.assert_not_called();start.assert_not_called()

@unittest.skipUnless(os.getenv('AGENTLAB_EXTENDED_UI_TESTS')=='1','Real Gradio callback integration')
class GradioSubmissionTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  import gradio as gr
  from src.ui import gradio_app as ui
  cls.gr=gr;cls.ui=ui;cls.demo=ui.build_app()
 @classmethod
 def tearDownClass(cls):cls.demo.close()
 def callback(self,name):
  for f in self.demo.fns.values():
   fn=f.fn
   if not fn or not getattr(fn,'__closure__',None):continue
   cells={n:c.cell_contents for n,c in zip(fn.__code__.co_freevars,fn.__closure__)}
   if getattr(cells.get('callback'),'__name__',None)==name:
    if name!='send' or cells.get('show_chat'):return fn,f
  self.fail('Missing callback '+name)
 def test_preparation_refresh_has_neutral_badge_and_no_resume(self):
  callback,registered=self.callback('refresh')
  with patch.object(runs,'get_run_status',side_effect=runs.RunPreparing('planning')),patch.object(runs,'get_run_workspace',return_value=Path('workspace')):
   values=callback('a'*32,[{'role':'user','content':'Build an app'}])
  self.assertEqual(len(values),len(registered.outputs));self.assertIn('Preparing',values[1].value);self.assertNotIn('task-state--error',values[1].value);self.assertFalse(values[7].visible)
 def test_deployment_callback_waits_for_first_checkpoint(self):
  callback,_=self.callback('deployed_app')
  with patch.object(deployments,'automatic',return_value={'status':'PREPARING'}),patch.object(runs,'get_run_status',side_effect=AssertionError('must not query incomplete state again')):
   note,chat,timer=callback('a'*32,[])
  self.assertIn('Preparing',note);self.assertTrue(timer.active)
 def test_corruption_is_not_hidden_as_preparation(self):
  callback,_=self.callback('refresh')
  with patch.object(runs,'get_run_status',side_effect=ValueError('broken checkpoint')):
   with self.assertRaises(self.gr.Error):callback('a'*32,[])
 def badge(self,frame,registered):
  return next(value.value for output,value in zip(registered.outputs,frame) if output.elem_id=="task-status")
 def test_first_stream_frame_clears_old_failure_without_running_worker(self):
  callback,registered=self.callback('send')
  with patch.object(self.ui,'create_assistant',side_effect=AssertionError('worker must not start before initial frame')):
   stream=callback('Build an app','','',[],None,'Default roles',[{'role':'assistant','content':'Old failed task'}]);frame=next(stream);stream.close()
  self.assertEqual(len(frame),len(registered.outputs));self.assertIn('Preparing',self.badge(frame,registered));self.assertNotIn('task-state--error',self.badge(frame,registered))
 def test_run_started_event_updates_badge_before_checkpoint(self):
  callback,registered=self.callback('send');release=threading.Event();run='a'*32
  class Session:
   session_id='session'
   def reply(self,*args,**kwargs):self.on_task_started(run);release.wait(10)
   def history(self):return [{'role':'user','content':'Build an app'},{'role':'assistant','content':'Done'}]
  with patch.object(self.ui,'resume_assistant',return_value=Session()),patch.object(self.ui,'list_recent_sessions',return_value=[]),patch.object(self.ui.scenarios,'list_groups',return_value=[]):
   stream=callback('Build an app','','',[],None,'Default roles',[])
   try:
    next(stream);frame=next(stream);self.assertEqual(len(frame),len(registered.outputs));self.assertEqual(frame[2],run);self.assertIn('Running',self.badge(frame,registered));self.assertNotIn('task-state--error',self.badge(frame,registered))
   finally:release.set();list(stream)
 def test_actual_submission_error_still_renders_failure(self):
  callback,registered=self.callback('send')
  with patch.object(self.ui,'resume_assistant',side_effect=ValueError('real request error')):
   stream=callback('Build an app','','',[],None,'Default roles',[]);frames=list(stream)
  self.assertIn('task-state--error',self.badge(frames[-1],registered));self.assertIn('Request failed: real request error',str(frames[-1][0]))

 def test_auto_deployment_disabled_still_handles_preparation(self):
  callback,_=self.callback('deployed_app')
  with patch.object(deployments,'automatic',return_value={'status':'NOT_DEPLOYED'}),patch.object(runs,'get_run_status',side_effect=runs.RunPreparing('planning')):
   note,chat,timer=callback('a'*32,[])
  self.assertIn('Preparing',note);self.assertTrue(timer.active)
 def test_submission_failure_is_preserved_through_refresh_before_checkpoint(self):
  callback,_=self.callback('refresh');history=[{'role':'user','content':'Build an app'},{'role':'assistant','content':'Request failed: disk failure','_submission_error':True}]
  with patch.object(runs,'get_run_status',side_effect=runs.RunPreparing('planning')),patch.object(runs,'get_run_workspace',return_value=Path('workspace')):
   frame=callback('a'*32,history)
  self.assertIn('task-state--error',frame[1].value);self.assertEqual(frame[0][-1],{'role':'assistant','content':'Request failed: disk failure'})
