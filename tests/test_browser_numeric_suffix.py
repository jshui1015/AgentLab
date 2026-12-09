import unittest
from src.evaluation.browser_acceptance import validate_plan
from src.evaluation.browser_planning import validate_selector_repair
class MetricTests(unittest.TestCase):
 def test_metric_label_repair_preserves_oracle(self):
  before={'entry':'app.py','framework':'flask','steps':[{'action':'assert_number','selector':'#summary','value':4}]}
  after={**before,'steps':[{**before['steps'][0],'numeric_suffix':'active bookings'}]}
  validate_selector_repair(before,after,source_text='active bookings')
  after['steps'][0]['value']=5
  with self.assertRaises(ValueError):validate_selector_repair(before,after,source_text='active bookings')
 def test_unknown_label_rejected(self):
  before={'steps':[{'action':'assert_number','selector':'#s','value':4}]}
  after={'steps':[{**before['steps'][0],'numeric_suffix':'invented'}]}
  with self.assertRaises(ValueError):validate_selector_repair(before,after,source_text='real label')
 def test_label_cannot_be_expected_number(self):
  with self.assertRaises(ValueError):validate_plan({'steps':[{'action':'assert_number','selector':'#s','value':4,'numeric_suffix':'4'}]})
