import unittest
from pathlib import Path
from src.orchestration.defect_ledger import update
from src.orchestration.artifacts import complete_planned_inputs
from src.orchestration.models import SubTask
class DocumentRepairTests(unittest.TestCase):
 def review(self,digest,passed,attempt):
  return {'success':passed,'feedback':'Independent source comparison','document_review':{'kind':'independent_document_review','passed':passed,'attempt':attempt,'outputs':{'README.md':digest},'inputs':{'app.py':'source'}}}
 def test_changed_document_can_resolve_with_independent_review(self):
  ledger={};r=self.review('old',False,1);r['defects']=[{'files':['README.md'],'command':'Compare cancellation description to source','expected':'accurate','actual':'wrong'}]
  update(ledger,'docs',r,1);update(ledger,'docs',self.review('old',True,2),2)
  self.assertEqual(next(iter(ledger.values()))['status'],'UNVERIFIED')
  update(ledger,'docs',self.review('new',True,3),3)
  self.assertEqual(next(iter(ledger.values()))['status'],'RESOLVED')
 def test_doc_vs_source_mismatch_resolves_when_upstream_source_input_changes(self):
  ledger={}
  r=self.review('same-doc',False,1)
  r['defects']=[{'files':['README.md','app.py'],'command':'Compare README with app.py','expected':'match','actual':'mismatch'}]
  update(ledger,'docs',r,1)
  # Neither doc nor source changed -> still UNVERIFIED
  update(ledger,'docs',self.review('same-doc',True,2),2)
  self.assertEqual(next(iter(ledger.values()))['status'],'UNVERIFIED')
  # Upstream source input fixed to match README -> RESOLVED
  fixed=self.review('same-doc',True,3)
  fixed['document_review']['inputs']['app.py']='fixed-source'
  update(ledger,'docs',fixed,3)
  self.assertEqual(next(iter(ledger.values()))['status'],'RESOLVED')
 def test_code_and_named_tests_still_require_runtime_evidence(self):
  for file,command in [('app.py','GET /'),('README.md','python test_app.py')]:
   ledger={};r=self.review('old',False,1);r['defects']=[{'files':[file],'command':command,'expected':'pass','actual':'failed'}]
   update(ledger,'docs',r,1);update(ledger,'docs',self.review('new',True,2),2)
   self.assertEqual(next(iter(ledger.values()))['status'],'UNVERIFIED')
 def test_document_waits_for_related_tests_without_cycles(self):
  def node(identity,deps,outputs):
   x=SubTask('task','Write usage documentation' if identity=='docs' else identity,('correct',),id=identity);x.assigned_agent_id='coder';x.dependencies=tuple(deps);x.output_files=tuple(outputs);x.input_files=();return x
  core=node('core',[],['app.py']);tests=node('tests',['core'],['tests/test_app.py']);docs=node('docs',['core'],['README.md']);later=node('later',['docs'],['test_later.py'])
  complete_planned_inputs([core,tests,docs,later],coder_ids={'coder'})
  self.assertIn('tests',docs.dependencies);self.assertIn('tests/test_app.py',docs.input_files);self.assertNotIn('later',docs.dependencies)

 def test_code_revision_receives_owned_draft_hash(self):
  import hashlib,json
  from unittest.mock import patch
  from tests.test_application_runs import ApplicationRunTests
  from src.application import runs
  fixture=ApplicationRunTests();fixture.setUp()
  try:
   fixture.plan=fixture.plan.replace('report.md','solution.py')
   raw=json.loads(fixture.task_path.read_text());raw['outputs']=['solution.py'];fixture.task_path.write_text(json.dumps(raw))
   seen=[];reviews=[]
   def execute(task,agent,executor,context,**options):
    seen.append(options.get('inherited_draft_digests',{}))
    (task.workspace/'solution.py').write_text('VALUE=1')
    return {'status':'SUCCEEDED','events':[]}
   def verify(*args,**options):
    reviews.append(1)
    return {'success':len(reviews)>1,'revision_required':len(reviews)==1,'feedback':'retry once'}
   with fixture.runtime(output='solution.py'),patch.object(runs,'run_tool_loop',side_effect=execute),patch.object(runs,'verify_with_agent',side_effect=verify):
    result=runs.start_run(fixture.task_path,max_revisions=1,max_workers=1)
   self.assertEqual(result['status'],'SUCCEEDED',result)
   self.assertEqual(seen,[{}, {'solution.py':hashlib.sha256(b'VALUE=1').hexdigest()}])
  finally:fixture.doCleanups()

 def test_final_package_ignores_unused_previous_code_but_not_imported_dependencies(self):
  from src.evaluation.delivery_integrity import check_delivery
  files={'app.py':'print("new")','previous/app.py':'render_template("old.html")'}
  self.assertTrue(check_delivery(files,delivery_files=['app.py'])['success'])
  files['app.py']='from previous import app'
  self.assertFalse(check_delivery(files,delivery_files=['app.py'])['success'])
  files['app.py']='render_template("missing.html")'
  self.assertFalse(check_delivery(files,delivery_files=['app.py'])['success'])

 def test_failed_then_passed_same_suite_can_resolve_without_erasing_history(self):
  ledger={};update(ledger,'qa',{'success':False,'defects':[{'files':['app.py'],'command':'python test_app.py','expected':'pass','actual':'fail'}]},1)
  events=[{'action':'run_python','arguments':{'path':'test_app.py'},'result':{'success':value}} for value in (False,True)]
  update(ledger,'qa',{'success':True,'execution':{'events':events}},2)
  item=next(iter(ledger.values()));self.assertEqual(item['status'],'RESOLVED');self.assertEqual(len(events),2);self.assertEqual(len(item['failure_history']),1)
 def test_later_failed_same_suite_or_unrelated_success_remains_unverified(self):
  for entries in ([('test_app.py',True),('test_app.py',False)],[('test_app.py',False),('test_other.py',True)]):
   ledger={};update(ledger,'qa',{'success':False,'defects':[{'files':['app.py'],'command':'python test_app.py','expected':'pass','actual':'fail'}]},1)
   events=[{'action':'run_python','arguments':{'path':path},'result':{'success':success}} for path,success in entries]
   update(ledger,'qa',{'success':True,'execution':{'events':events}},2)
   self.assertEqual(next(iter(ledger.values()))['status'],'UNVERIFIED')
