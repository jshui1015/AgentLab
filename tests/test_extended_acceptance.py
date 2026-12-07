import os
import unittest
from src.evaluation.browser_acceptance import validate_plan, check_browser
from src.evaluation.cli_acceptance import check_cli

CLI_HEADER = "import argparse,json,csv\nfrom decimal import Decimal\np=argparse.ArgumentParser();p.add_argument('--input');p.add_argument('--output');a=p.parse_args()\n"
CLI = {
 'text_cleanup_cli':CLI_HEADER+"text=open(a.input,encoding='utf-8').read();rows=[' '.join(x.split()) for x in text.splitlines() if x.strip()];open(a.output,'w',encoding='utf-8').write(''.join(x+'\\n' for x in rows))",
 'csv_totals_cli':CLI_HEADER+"totals={}\nfor r in csv.DictReader(open(a.input,encoding='utf-8')):totals[r['category']]=totals.get(r['category'],Decimal(0))+Decimal(r['amount'])\njson.dump({k:float(v) for k,v in totals.items()},open(a.output,'w',encoding='utf-8'))",
 'stats_json_cli':CLI_HEADER+"v=json.load(open(a.input));json.dump(dict(count=len(v),sum=sum(v),min=min(v) if v else None,max=max(v) if v else None,mean=sum(v)/len(v) if v else None),open(a.output,'w'))"
}
HTML = """<!doctype html><html><head><link rel="icon" href="data:,"></head><body>
<form id="form"><input id="name"><button>Add</button></form><ul id="names"></ul>
<input id="date" type="date" value="2026-12-01"><p id="count">3 bookings</p>
<svg id="chart" width="200" height="100"><rect id="bar" width="150" height="80" fill="purple"/></svg>
<script>
document.querySelector('#form').onsubmit=e=>{e.preventDefault();let n=document.createElement('li');n.textContent=document.querySelector('#name').value;document.querySelector('#names').appendChild(n)};
document.querySelector('#date').onchange=()=>{document.querySelector('#count').textContent='1 booking';document.querySelector('#bar').setAttribute('width','50')};
</script></body></html>"""
PLAN={'path':'/','steps':[
 {'action':'fill','selector':'#name','value':'Alice'},
 {'action':'click','selector':'button'},
 {'action':'assert_text','selector':'#names li','value':'Alice'},
 {'action':'capture','selector':'#chart','name':'chart','mode':'screenshot'},
 {'action':'fill','selector':'#date','value':'2026-12-02'},
 {'action':'click','selector':'#count'},
 {'action':'assert_text','selector':'#count','value':'1 booking'},
 {'action':'assert_attribute','selector':'#bar','attribute':'width','value':'50'},
 {'action':'assert_changed','selector':'#chart','name':'chart','mode':'screenshot'}]}

class AcceptancePlanTests(unittest.TestCase):
 def test_rejects_external_page_or_arbitrary_code(self):
  for plan in ({'path':'https://evil.test','steps':PLAN['steps']},{'steps':[{'action':'evaluate','selector':'body','value':'fetch()'}]}):
   with self.assertRaises(ValueError):validate_plan(plan)

@unittest.skipUnless(os.environ.get('AGENTLAB_EXTENDED_DOCKER_TESTS')=='1','Opt-in fixed Docker acceptance integration')
class ExternalDockerTests(unittest.TestCase):
 evidence={}
 def test_cli_profiles_accept_correct_and_reject_wrong(self):
  for profile,script in CLI.items():
   with self.subTest(profile=profile):
    correct=check_cli({'app.py':script},profile)
    wrong_code={
     'text_cleanup_cli':CLI_HEADER+"open(a.output,'w',encoding='utf-8').write(open(a.input,encoding='utf-8').read())",
     'csv_totals_cli':CLI_HEADER+"json.dump({r['category']:float(r['amount']) for r in csv.DictReader(open(a.input,encoding='utf-8'))},open(a.output,'w',encoding='utf-8'))",
     'stats_json_cli':CLI_HEADER+"v=json.load(open(a.input));json.dump(dict(count=len(v),sum=len(v),min=min(v) if v else None,max=max(v) if v else None,mean=len(v) if v else None),open(a.output,'w'))"}
    wrong=check_cli({'app.py':wrong_code[profile]},profile)
    self.evidence[profile]={'correct':correct,'wrong':wrong}
    self.assertTrue(correct['success'],correct)
    self.assertFalse(wrong['success'],wrong)
    self.assertFalse(wrong['infrastructure_error'],wrong)
 def test_real_browser_form_date_pixels_and_failures(self):
  correct=check_browser({'index.html':HTML},PLAN)
  pixel_plan=dict(PLAN,steps=[s for s in PLAN['steps'] if s['action']!='assert_attribute'])
  unchanged=check_browser({'index.html':HTML.replace("setAttribute('width','50')","setAttribute('width','150')")},pixel_plan)
  error=check_browser({'index.html':HTML.replace('</script>',"throw new Error('deliberate page failure');</script>")},PLAN)
  self.evidence['browser']={'correct':correct,'unchanged':unchanged,'page_error':error}
  self.assertTrue(correct['success'],correct)
  self.assertFalse(unchanged['success'],unchanged)
  self.assertFalse(error['success'],error)
  self.assertTrue(error.get('page_errors'),error)
