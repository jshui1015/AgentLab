"""Replay a trusted declarative browser plan against an exact published directory."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.evaluation.browser_acceptance import check_browser
from src.orchestration.tasks import load_task_definition

def main():
 p=argparse.ArgumentParser();p.add_argument('--task',required=True);p.add_argument('--artifacts',required=True);p.add_argument('--report',required=True);a=p.parse_args()
 definition=load_task_definition(Path(a.task))
 if not definition.browser_checks:p.error('Task must declare browser_checks')
 root=Path(a.artifacts).resolve();contents={}
 for name in definition.outputs:
  source=root/name
  if source.is_symlink() or not source.resolve().is_relative_to(root):p.error('Invalid artifact path')
  contents[name]=source.read_text(encoding='utf-8')
 config=definition.browser_checks
 result=check_browser(contents,{k:v for k,v in config.items() if k in {'path','steps'}},entry=config['entry'],kind=config['framework'])
 Path(a.report).write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result));return 0 if result['success'] else 1
if __name__=='__main__':raise SystemExit(main())
