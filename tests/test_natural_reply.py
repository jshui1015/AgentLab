import json,unittest,tempfile
from pathlib import Path
from unittest.mock import Mock,patch
from src.application import natural_reply
from src.application.conversation_facts import Fact,result_facts
from src.application import conversation_service as service

class NaturalReplyTests(unittest.TestCase):
 def setUp(self):natural_reply._cache.clear()
 def test_supported_paraphrase_is_used_and_audited(self):
  client=Mock();client.complete_json.side_effect=[json.dumps({'paragraphs':[{'text':'The report has been generated.','evidence_ids':['output']}]}),' {"supported": true}']
  with tempfile.TemporaryDirectory() as folder:
   facts=[Fact('output','Generated report.','报告已生成。','outputs')]
   answer=natural_reply.compose(facts,'en',client,audit_dir=Path(folder))
   self.assertEqual(answer,'The report has been generated.')
   self.assertTrue(json.loads(next(Path(folder).glob('*.json')).read_text())['accepted'])
   self.assertEqual(natural_reply.compose(facts,'en',client,audit_dir=Path(folder)),answer)
   self.assertEqual(client.complete_json.call_count,2)
 def test_unsupported_deployment_claim_falls_back(self):
  client=Mock();client.complete_json.side_effect=[json.dumps({'paragraphs':[{'text':'Deployed successfully.','evidence_ids':['output']}]}),'{"supported":false}']
  self.assertEqual(natural_reply.compose([Fact('output','Generated report.','报告已生成。','outputs')],'en',client),'Generated report.')
 def test_model_cannot_supply_link(self):
  client=Mock();client.complete_json.return_value=json.dumps({'paragraphs':[{'text':'Open https://evil.test','evidence_ids':['output']}]})
  self.assertEqual(natural_reply.compose([Fact('output','Generated report.','报告已生成。','outputs')],'en',client),'Generated report.')
 def test_goal_stage_remaining_are_separate_facts(self):
  facts=result_facts({'status':'RUNNING','subtasks':[{'goal':'Implement export','status':'RUNNING'},{'goal':'Verify export','status':'PENDING'}]},{'original_user_request':'Add CSV export'},[])
  self.assertEqual({f.id for f in facts},{'goal','active','remaining'})
 def test_missing_decision_record_is_not_fabricated(self):
  with patch.object(service,'store') as store:
   store.return_value.load.return_value={}
   answer=service.immediate_reply({'kind':'answer','answer_scope':'recorded_decisions','request':'Why SQLite?'},None)
  self.assertIn('No historical design rationale',answer)
 def test_recorded_proposal_is_labeled_as_proposed_not_executed(self):
  with patch.object(service,'store') as store,patch('src.application.natural_reply.runtime_compose',return_value='Explained') as render:
   store.return_value.load.return_value={'proposal':{'text':'SQLite is a simple option','message_id':'m1'},'confirmed_requirements':[{'text':'Use SQLite','message_id':'m2'}]}
   answer=service.immediate_reply({'kind':'answer','answer_scope':'recorded_decisions','request':'Why SQLite?'},None)
  self.assertEqual(answer,'Explained');facts=render.call_args.args[0]
  self.assertIn('not proof',next(f.en for f in facts if f.id=='proposal'));self.assertEqual(facts[0].source,'message:m2')
