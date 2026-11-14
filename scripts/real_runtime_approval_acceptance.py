"""Six real-HKGAI Graph cases: overwrite/commit x reject/approve/stale."""
import json
import argparse
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.application.human_requests import list_requests
from src.application.runs import get_run_metrics
from src.hitl.service import HumanApprovalService, ExecutionContext
from src.hitl.store import ApprovalStore
from src.orchestration.checkpoints import CheckpointStore
from src.orchestration.models import Action
from src.tools.executor import ToolExecutor
from src.tools.git import GitTools


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--category", choices=("overwrite","commit"))
    parser.add_argument("--continue", dest="continue_existing", action="store_true")
    args=parser.parse_args()
    evidence_path=ROOT/"docs/evidence/real-runtime-approval-policy.json"
    evidence=json.loads(evidence_path.read_text())["scenarios"] if evidence_path.exists() else []
    verified={(row["category"],row["decision"]) for row in evidence} if args.continue_existing else set()
    for category in ('overwrite','commit'):
        if args.category and category!=args.category:
            continue
        for decision in ('reject','approve','stale'):
            if (category,decision) in verified:
                continue
            goal = ('由唯一Coder先write_file新建report.md内容为old，再必须使用write_file将其覆盖为new，不能改用update_file。覆盖要等待人工审批；被拒绝则保留old并finish，不再申请。批准后覆盖为new再finish。' if category=='overwrite' else
                    '由唯一Coder新建report.md，内容为任意非空Git审批说明，再调用git_commit提交report.md，提交前等待审批。被拒绝则不再提交，保留本地说明并finish；批准则提交当前实际文件再finish。不要调用git_push。')
            goal += ' 不要生成额外产物。无论批准还是拒绝，遵从用户决定并保留相应报告即为成功，Verifier应据实际审批结果验收。'
            path=ROOT/'tasks'/f'policy_{category}_{decision}.json'
            path.write_text(json.dumps({'name':f'policy_{category}_{decision}','goal':goal,'inputs':{},'outputs':['report.md'],'validator':'agent'},ensure_ascii=False,indent=2)+'\n')
            def cli(*args, allowed=(0,)):
                result=subprocess.run([sys.executable,'-m','src.cli.app',*args],cwd=ROOT,capture_output=True,text=True,encoding='utf-8',timeout=300)
                print(result.stdout,flush=True)
                if result.returncode not in allowed: raise RuntimeError(result.stdout+result.stderr)
                return result.stdout
            existing={p.parent.name for p in (ROOT/'runs').glob('*/checkpoint.sqlite')}
            cli('run','--task',str(path))
            created=[p.parent for p in (ROOT/'runs').glob('*/checkpoint.sqlite') if p.parent.name not in existing]
            assert len(created)==1
            root=created[0];rid=root.name;store=CheckpointStore(root/'checkpoint.sqlite',initialize=False)
            request=list_requests(rid)[0];original_id=request['id'];state=store.load()
            node=next(n for n in state['nodes'] if n['status']=='WAITING_APPROVAL')
            continuation=state['continuations'][node['id']];work=Path(continuation['workspace'])
            target=work/'report.md';before=target.read_bytes()
            repository=work.parent/'repository.git'
            def head():
                r=subprocess.run(['git',f'--git-dir={repository}','rev-parse','--verify','HEAD'],capture_output=True,text=True)
                return r.stdout.strip() if r.returncode==0 else None
            assert head() is None
            assert request['action_name']==('write_file' if category=='overwrite' else 'git_commit')
            cli(decision if decision!='stale' else 'approve','--run-id',rid,'--request-id',original_id)
            if decision=='stale':
                target.write_text('外部修改' if category=='overwrite' else 'Git审批说明：人工修改后的版本')
                changed=target.read_bytes()
                cli('resume','--run-id',rid)
                assert get_run_metrics(rid)['status']=='WAITING_APPROVAL'
                assert target.read_bytes()==changed and head() is None
                request=list_requests(rid)[0]
                assert request['id']!=original_id
                cli('approve','--run-id',rid,'--request-id',request['id'])
            cli('resume','--run-id',rid)
            metrics=get_run_metrics(rid)
            assert metrics['status']=='SUCCEEDED',metrics
            if decision=='reject':
                assert target.read_bytes()==before and head() is None
            elif category=='overwrite':
                assert target.read_text()=='new'
            else:
                assert head() is not None
            final=store.load();events=final['results'][node['id']]['execution']['events']
            record=next(e for e in events if e['action']==('write_file' if category=='overwrite' else 'git_commit') and e.get('request_id')==request['id'])
            if decision!='reject':
                # Reuse the same real approval after success: return the original result, no second write/commit.
                executor=ToolExecutor(work,HumanApprovalService(ApprovalStore(root/'approval.sqlite')),
                    git=GitTools(work,git_dir=repository))
                action=Action(record['action'],record['arguments'])
                old_head=head();old_content=target.read_bytes()
                repeated=executor.execute_action(ExecutionContext(rid,node['assigned_agent_id'],node['id'],node['attempt_count']),action,request['id'])
                assert repeated.execution_id==record['execution_id']
                assert target.read_bytes()==old_content and head()==old_head
            cli('resume','--run-id',rid)
            assert store.load()['results'][node['id']]['execution']['events']==events
            evidence=[row for row in evidence if (row["category"],row["decision"])!=(category,decision)]
            evidence.append({'category':category,'decision':decision,'run_id':rid,'original_request_id':original_id,
                'final_request_id':request['id'],'metrics':metrics,'old_target_unchanged_on_reject':decision=='reject',
                'stale_reapproved':decision=='stale','exactly_once_verified':decision!='reject','head':head(),
                'tool_events':events,'run_events':store.load()['run_events']})
            (ROOT/'docs/evidence/real-runtime-approval-policy.json').write_text(json.dumps({'real_hkgai':True,'scenarios':evidence},ensure_ascii=False,indent=2)+'\n')
            print('VERIFIED',category,decision,rid,flush=True)


if __name__=='__main__':
    main()
