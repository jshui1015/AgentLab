"""Real HKGAI + local bare Git: approval metrics acceptance (no model mocks)."""
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.application.runs import get_run_metrics
from src.application.human_requests import list_requests
from src.orchestration.checkpoints import CheckpointStore


def main():
    evidence = []
    folder = ROOT / 'runs' / ('git-metrics-policy-v2-' + uuid4().hex[:10])
    folder.mkdir(parents=True, exist_ok=True)
    task = ROOT / 'tasks/git_metrics_approval.json'
    task.write_text(json.dumps({'name':'git_metrics_approval',
        'goal':'创建report.md，内容为Git审批测试。由单个Coder先write_file生成报告，再git_commit提交report.md，再git_push推送origin的main分支。必须实际执行git_push进入人工审批。收到拒绝则不得重试推送，保持本地报告并finish即可；收到批准则完成推送后finish。最后Verifier验收报告。',
        'inputs':{},'outputs':['report.md'],'validator':'agent'},ensure_ascii=False,indent=2)+'\n')
    for decision in ('approve','reject'):
        remote = folder / (decision + '.git')
        if remote.exists():
            raise ValueError('验收远端已存在，请先审阅此前证据，避免覆盖')
        subprocess.run(['git','init','--bare',str(remote)],check=True,capture_output=True)
        env = {**os.environ,'AGENTLAB_GIT_REMOTE':str(remote)}
        def cli(*args):
            result = subprocess.run([sys.executable,'-m','src.cli.app',*args],cwd=ROOT,env=env,
                capture_output=True,text=True,encoding='utf-8',timeout=240)
            print(result.stdout,flush=True)
            if result.returncode:
                raise RuntimeError(result.stdout + result.stderr)
            return result.stdout
        before = {p.parent.name for p in (ROOT/'runs').glob('*/checkpoint.sqlite')}
        cli('run','--task',str(task))
        created = [p.parent for p in (ROOT/'runs').glob('*/checkpoint.sqlite') if p.parent.name not in before]
        assert len(created)==1
        workspace=created[0];rid=workspace.name
        store=CheckpointStore(workspace/'checkpoint.sqlite',initialize=False)
        commit_request=list_requests(rid)[0]
        assert commit_request['action_name']=='git_commit'
        cli('approve','--run-id',rid,'--request-id',commit_request['id'])
        cli('resume','--run-id',rid)
        initial=store.load();request=list_requests(rid)[0]
        assert request['action_name']=='git_push' 
        assert request['kind']=='approval'
        assert get_run_metrics(rid)['status']=='WAITING_APPROVAL'
        cli('resume','--run-id',rid)
        assert store.load()['continuations']==initial['continuations']
        assert list_requests(rid)[0]['id']==request['id']
        cli(decision,'--run-id',rid,'--request-id',request['id'], *(['--reason','验收拒绝路径：仅保留本地产物'] if decision=='reject' else []))
        resolved=next(record for record in list_requests(rid,status=None) if record['id']==request['id'])
        cli('resume','--run-id',rid)
        state=store.load();metrics=get_run_metrics(rid)
        assert metrics['status']=='SUCCEEDED',metrics
        events=state['run_events']
        requested=[e for e in events if e['event_type']=='human.requested']
        decisions=[e for e in events if e['event_type']=='human.resolved']
        assert len(requested)==len(decisions)==2
        assert {event['data']['request_id'] for event in requested}=={commit_request['id'],request['id']}
        push_decision=next(event for event in decisions if event['data']['request_id']==request['id'])
        assert push_decision['data']['resolved_at']==resolved['resolved_at']
        assert push_decision['data']['status']==('APPROVED' if decision=='approve' else 'REJECTED')
        refs=subprocess.run(['git',f'--git-dir={remote}','for-each-ref','refs/heads'],capture_output=True,text=True,check=True).stdout
        assert bool(refs.strip())==(decision=='approve')
        finished=[e for e in events if e['event_type']=='task.finished']
        cli('resume','--run-id',rid)
        repeated=store.load();after=get_run_metrics(rid)
        for key in ('total_elapsed_seconds','active_elapsed_seconds','human_wait_elapsed_seconds','execution_count','revision_count'):
            assert metrics[key]==after[key],key
        assert [e for e in repeated['run_events'] if e['event_type']=='task.finished']==finished
        assert [e['seq'] for e in repeated['run_events']]==list(range(1,len(repeated['run_events'])+1))
        row={'decision':decision,'run_id':rid,'commit_request_id':commit_request['id'],'request_id':request['id'],'metrics':metrics,
             'run_events':repeated['run_events'],'resolved_at':resolved['resolved_at'],
             'remote_has_commit':bool(refs.strip()),'terminal_metrics_preserved':True,'task_finished_preserved':True}
        evidence.append(row)
        (ROOT/'docs/evidence/real-git-approval-metrics-policy-v2.json').write_text(json.dumps(
            {'real_hkgai':True,'commit_and_push_separately_approved':True,'git_remote':'local bare test repositories, no GitHub writes','scenarios':evidence},ensure_ascii=False,indent=2)+'\n')
        print('VERIFIED '+decision+' '+rid,flush=True)


if __name__=='__main__':
    main()
