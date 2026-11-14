import tempfile,json
from pathlib import Path
from src.hitl.service import ExecutionContext,HumanApprovalService
from src.hitl.store import ApprovalStore
from src.tools.executor import ToolExecutor
from src.orchestration.models import Action
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp);work=root/'work';work.mkdir()
 (work/'helpers.py').write_text('VALUE=42\n')
 (work/'data.txt').write_text('input')
 code='''from pathlib import Path
from helpers import VALUE
assert Path("data.txt").read_text()=="input"
try:
 Path("helpers.py").write_text("changed")
 raise AssertionError("code writable")
except OSError:
 pass
Path("report.md").write_text(str(VALUE))
print("readonly snapshot PASS")
'''
 (work/'main.py').write_text(code)
 human=HumanApprovalService(ApprovalStore(root/'approval.sqlite'))
 executor=ToolExecutor(work,human,writable_outputs=('report.md',))
 ctx=ExecutionContext('snapshot-test','coder','code',1);action=Action('run_python',{'path':'main.py'})
 waiting=executor.execute_action(ctx,action);assert waiting.status=='WAITING_APPROVAL',waiting
 human.decide_approval(ctx.task_id,waiting.request_id,'approve')
 result=executor.execute_action(ctx,action,waiting.request_id)
 assert result.status=='SUCCEEDED',result
 assert (work/'report.md').read_text()=='42'
 repeated=executor.execute_action(ctx,action,waiting.request_id)
 assert repeated.execution_id==result.execution_id
 print(json.dumps({'status':result.status,'stdout':result.result.output,'readonly_code':True,'collected_output':'42','replay_same_execution':True}))
