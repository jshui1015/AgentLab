"""Real configured model, natural-language discussion → implementation evidence."""
import json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application.assistant import create_assistant
from src.application import chat,runs
REPORT=ROOT/'docs/evidence/conversation-live-20261208.json'
cases=[('software',[
 'I need a small Python standard-library module unique_names.py that removes duplicate attendee names while preserving the first spelling and order. Before implementing, explain your approach so I can review it.',
 'Treat names case-insensitively, ignore leading and trailing whitespace, and skip empty names. Keep the first trimmed spelling. Do not build it yet.',
 'Go ahead and implement that agreed design now. Deliver the Python module, a short README.md, and actually run independent tests for duplicates, whitespace and empty input.']),
 ('document',[
 'I need an English Markdown handover note for a student workshop organizer. First discuss the structure with me, without creating files yet.',
 'Include preparation, registration, waiting-list handling, check-in and cancellation. Keep it under 500 words, with practical steps rather than code. Still just discuss the plan.',
 'Please create handover.md using the agreed plan now. Do not produce code or search the web.']),
 ('analysis',[
 'I need an offline sales analysis report. First propose a short analysis plan and wait before producing files. The records are: North January 120; North February 180; South January 200; South February 150. Values are HKD.',
 'Use only those four records. Compare regions and months, and include arithmetic checks in the report. Output English Markdown, with no separate checking script. Please keep this as a discussion for now.',
 'Now produce sales_report.md according to the agreed plan. Use the four records already supplied, include totals and month-over-month changes, and do not search online.'])]
import argparse
parser=argparse.ArgumentParser();parser.add_argument('--case',choices=[c[0] for c in cases]);parser.add_argument('--report',type=Path);options=parser.parse_args()
if options.report:REPORT=options.report
if REPORT.exists():raise ValueError('Evidence already exists; choose a new report path')
if options.case:cases=[c for c in cases if c[0]==options.case]
record={'provider':'configured DeepSeek','date':'2026-12-08','cases':[]}
def save():REPORT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
for name,turns in cases:
 session=create_assistant();entry={'name':name,'session_id':session.session_id,'turns':[]};record['cases'].append(entry);save()
 for text in turns:
  turn={'user':text,'status':'RUNNING'};entry['turns'].append(turn);save();started=time.monotonic()
  try:
   answer=session.reply(text);turn.update(status='RETURNED',answer=answer,seconds=time.monotonic()-started)
   current=session.latest_run_id()
   if current:entry['run_id']=current;entry['status']=runs.get_run_status(current)['status']
  except Exception as exc:
   turn.update(status='ERROR',error=str(exc),seconds=time.monotonic()-started);entry['status']='ERROR';save();raise
  save();print(name,turn['status'],entry.get('status','DISCUSSION'),flush=True)
 if not entry.get('run_id'):entry['status']='NO_GRAPH_RUN'
 save()
print(json.dumps({c['name']:c.get('status') for c in record['cases']}),flush=True)
