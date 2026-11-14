"""Real CLI/Graph/HITL, deterministic model and container-launch counter."""
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from src.application import runs
from src.cli.app import main
from src.agents.json_agent import JsonAgent
from src.config import Settings
from src.orchestration.models import ToolResult
from src.orchestration.checkpoints import CheckpointStore

ROOT=Path(sys.argv[1]);runs.PROJECT_ROOT=ROOT
os.environ["AGENTLAB_PYTHON_APPROVAL"] = "always"
args=sys.argv[2:]
phase='coder'
if args[0]=='resume':
    state=CheckpointStore(ROOT/'runs'/args[args.index('--run-id')+1]/'checkpoint.sqlite',initialize=False).load()
    active=next(iter(state.get('continuations',{}).values()),{})
    phase=active.get('stage','coder')


def action(name,**arguments): return json.dumps({'name':name,'arguments':arguments})


class Container:
    def execution_config(self):
        return {'image':'fake-pinned-image','network':'none','timeout':60 if (ROOT/'changed_config').exists() else 30}
    def run_snapshot(self,workspace,entry,outputs,paths):
        receipt={'phase':phase,'entry':entry,'files':{p.relative_to(workspace).as_posix():p.read_text() for p in workspace.rglob('*') if p.is_file()}}
        with (ROOT/'launches.jsonl').open('a') as stream: stream.write(json.dumps(receipt)+'\n')
        return ToolResult(True,output='PASS')


PLAN=json.dumps({'subtasks':[
 {'id':'code','goal':'生成模块并执行','capability':'coder','dependencies':[],
  'inputs':['data.txt'],'outputs':['heap.py','helpers.py'],'acceptance_criteria':['交付模块']},
 {'id':'verify','goal':'独立验收','capability':'verifier','dependencies':['code'],
  'inputs':['data.txt','heap.py','helpers.py'],'outputs':[],'acceptance_criteria':['独立测试通过']}]})


class Model:
    def complete_json(self,messages): return self.complete(messages)
    def complete(self,messages):
        system=messages[0]['content']
        if '被分配任务的Agent' in system: return action('accept_task')
        if 'subtasks' in system and '只返回JSON' in system: return PLAN
        previous=[]
        for message in messages:
            if message['role']=='assistant':
                try: previous.append(json.loads(message['content']))
                except ValueError: pass
        if '独立Verifier' in system:
            if not previous: return action('write_file',path='verification_tests/check.py',content='import heap\nassert True\n')
            if len(previous)==1: return action('run_python',path='verification_tests/check.py')
            last=json.loads(messages[-1]['content'])
            if last.get('result',{}).get('success') is False:
                return action('finish',passed=False,feedback='用户拒绝，未执行测试')
            return action('finish',passed=True,feedback='独立测试PASS')
        if not previous: return action('write_file',path='heap.py',content='import helpers\nprint(helpers.value())\n')
        if len(previous)==1: return action('write_file',path='helpers.py',content='def value(): return 1\n')
        if len(previous)==2: return action('run_python',path='heap.py')
        last=json.loads(messages[-1]['content'])
        if last.get('last_result',{}).get('success') is False:
            (ROOT/'coder_received_rejection').touch()
        return action('finish')


with patch.object(runs,'load_settings',return_value=Settings(provider='hkgai',api_key='test')), \
     patch.object(runs,'create_agent',side_effect=lambda *a:JsonAgent(Model())), \
     patch('src.tools.executor.DockerRunner',Container):
    raise SystemExit(main(args))
