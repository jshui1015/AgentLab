import unittest
from src.orchestration.defect_ledger import update
class BrowserRetestTests(unittest.TestCase):
 def test_only_matching_browser_retest_resolves_browser_defect(self):
  ledger={}
  update(ledger,'qa',{'success':False,'defects':[{'files':['index.html'],'command':'','expected':'navigation','actual':'missing'}],'browser_acceptance':{'features':[{'path':'/agenda','passed':False}]}},1)
  update(ledger,'qa',{'success':True,'browser_acceptance':{'success':True,'features':[{'path':'/other','passed':True}],'network':'none','image':'sha256:test'}},2)
  self.assertEqual(next(iter(ledger.values()))['status'],'UNVERIFIED')
  update(ledger,'qa',{'success':True,'browser_acceptance':{'success':True,'features':[{'path':'/agenda','passed':True}],'page_errors':[],'network':'none','image':'sha256:test'}},3)
  self.assertEqual(next(iter(ledger.values()))['status'],'RESOLVED')
  self.assertEqual(next(iter(ledger.values()))['retest']['kind'],'runtime_browser_retest')
 def test_claim_without_browser_execution_cannot_resolve(self):
  ledger={}
  update(ledger,'qa',{'success':False,'defects':[{'files':['index.html'],'command':'','expected':'navigation','actual':'missing'}],'browser_acceptance':{'features':[{'path':'/agenda','passed':False}]}},1)
  update(ledger,'qa',{'success':True,'browser_acceptance':{'success':True,'features':[{'path':'/agenda','passed':True}]}},2)
  self.assertEqual(next(iter(ledger.values()))['status'],'UNVERIFIED')
