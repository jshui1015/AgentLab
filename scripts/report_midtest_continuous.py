"""Report original six-task batch separately from any repair rerun; archive verified outputs."""
import json,hashlib,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.application import runs,human_requests
BASE=ROOT/'docs/evidence/midtest-continuous-original-batch.json'
NAMES={'software':('预约系统','仪表盘'),'newsroom':('校园新闻','写作检测事实核查'),'fund':('模拟投资提案','半导体 HTML 演示')}
def archive(run,relative):
 checkpoint=runs.read_run_checkpoint(run);source=runs.get_run_workspace(run);root=ROOT/'deliverables/Mid_Test_Continuous_20261204';target=root/relative;entries=[]
 for name in checkpoint['metadata']['task']['output_files']:
  original=source/name;destination=target/name
  if original.is_symlink() or not original.resolve().is_relative_to(source.resolve()):raise ValueError('Unsafe source artifact')
  if not destination.resolve().is_relative_to(root.resolve()):raise ValueError('Unsafe archive destination')
  data=original.read_bytes();destination.parent.mkdir(parents=True,exist_ok=True)
  if destination.exists() and destination.read_bytes()!=data:raise ValueError('Archive conflict; old evidence not overwritten')
  destination.write_bytes(data);entries.append({'path':str(destination.relative_to(ROOT).as_posix()),'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)})
 return entries
def main():
 baseline=json.loads(BASE.read_text(encoding='utf-8'));summary={'scope':'Original six fresh tasks; repair run reported separately','rows':[]};lines=['# Mid_Test 连续测试（2026-12-04 至 12-05）','',
 '使用真实 DeepSeek Flash，从三份老师角色文件创建三组群聊，依次发送各组两道原题。每组保持同一对话；只回应实际澄清、逐项核对受限审批，没有提供来源链接或人工修改生成应用。调用的是 CLI/Gradio 共用应用层，不是模拟前端点击。','',
 '| 场景 | 原始结果 | 成功节点/总节点 | 活跃执行（秒） | 人工等待（秒） | 返工次数 | 审批次数 |','|---|---|---:|---:|---:|---:|---:|']
 for scenario,group in baseline['scenarios'].items():
  for number,task in group['tasks'].items():
   m=task['metrics'];requests=human_requests.list_requests(task['run_id'],None);approvals=sum(x['kind']=='approval' and x['status']=='APPROVED' for x in requests)
   row={'scenario':scenario,'task':int(number),'name':NAMES[scenario][int(number)-1],'run_id':task['run_id'],'status':task['status'],'succeeded_nodes':m['succeeded_node_count'],'total_nodes':m['node_count'],'active_seconds':m['active_elapsed_seconds'],'human_wait_seconds':m['human_wait_elapsed_seconds'],'revisions':m['revision_count'],'approved_requests':approvals,'clarifications':sum(t.get('result',{}).get('status')=='NEEDS_CLARIFICATION' for t in task['turns'])}
   if task['status']=='SUCCEEDED':row['archived_outputs']=archive(task['run_id'],scenario+'/task_'+number)
   summary['rows'].append(row);lines.append('| '+row['name']+' | '+row['status']+f" | {row['succeeded_nodes']}/{row['total_nodes']} | {row['active_seconds']:.2f} | {row['human_wait_seconds']:.2f} | {row['revisions']} | {approvals} |")
 success=sum(r['status']=='SUCCEEDED' for r in summary['rows']);nodes=sum(r['succeeded_nodes'] for r in summary['rows']);total=sum(r['total_nodes'] for r in summary['rows']);summary.update(task_successes=success,task_total=6,task_completion_rate=success/6,succeeded_nodes=nodes,total_nodes=total,subtask_completion_rate=nodes/total)
 lines+=['',f'原始整题完成率：{success}/6 = {success/6:.1%}；最终子任务成功率：{nodes}/{total} = {nodes/total:.1%}。取消节点计入总节点，历史尝试不重复计成新节点。返工和同一节点内部模型重试是不同指标。','',
 '以上时间来自 Graph 检查点，活跃执行与审批等待分开，不包含全部对话澄清及入口意图解析时间。审批由编码助手核对后代为批准，属于人工介入，不能称为免审。','',
 '## 失败原因与修复','',
 '软件组 Task 2 的测试曾用同房间重叠预约做计数夹具，第二笔可能被正确拒绝，却期望同时计数。Agent 自行返工并修正夹具后，同一 test_app.py 的执行记录为失败→成功；台账仍因历史失败拒绝关闭缺陷，导致最终 QA 取消。该失败记录保持原样。','',
 '运行时已修为：每个测试入口采用最近一次真实执行结果判断；其他测试通过不能掩盖该入口失败，历史失败记录仍保留。正反例覆盖了失败→通过、通过→失败、不同测试通过等情况。']
 repair_path=ROOT/'docs/evidence/midtest-continuous-software-repair.json'
 if repair_path.exists():
  repair=json.loads(repair_path.read_text(encoding='utf-8'));summary['repair']={'run_id':repair.get('run_id'),'status':repair['status'],'metrics':repair.get('metrics'),'interventions':len(repair.get('interventions',[]))}
  if repair['status']=='SUCCEEDED':summary['repair']['archived_outputs']=archive(repair['run_id'],'software/task_2_repaired')
  lines+=['',f"单独补跑：`{repair.get('run_id')}`，状态 **{repair['status']}**。这不是原始六题批次的一部分，不将原始完成率改为 100%。"]
 lines+=['','## 独立检查与边界','',
 '半导体交付包含 16 页，真实 Chromium 的 15 步翻页、首尾边界和画面变化检查通过，无页面异常。模拟投资提案两项金额 700,000 + 300,000 = 1,000,000，70% + 30% = 100%，独立算术检查通过；不代表额外完成投资适当性评审。新闻与研究内容主要由独立 Agent 结合实际抓取资料验收，本批没有固定外部答案评分，因此 Graph 成功不能等同于所有事实均绝对正确。','',
 '交付归档：`deliverables/Mid_Test_Continuous_20261204/`。原始失败任务没有作为已验收交付归档。JSON 摘要中记录运行 ID、指标、文件 SHA256。','',
 '## 记录与复跑','',
 '- `docs/evidence/midtest-continuous-original-batch.json`：冻结的原始六题对话、指标及修复前源码哈希。',
 '- `docs/evidence/midtest-continuous-software-repair.json`：修复后单独补跑。',
 '- `docs/evidence/midtest-continuous-ledger-diagnostic.json`：原始失败事件和台账。',
 '- `docs/evidence/midtest-continuous-deck-browser.json`：15 步浏览器检查。',
 '- `docs/evidence/midtest-continuous-proposal-arithmetic.json`：算术核对。',
 '- `docs/evidence/midtest-continuous-repair-regression.json`：修复后的完整回归。','',
 '`scripts/midtest_continuous.py` 保存每次提交与续跑状态；拒绝静默重复提交。报告文件按本批次固定，重新开一批应使用新的报告路径，不覆盖本批历史。']
 (ROOT/'docs/midtest-continuous-20261204.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
 (ROOT/'docs/evidence/midtest-continuous-summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({k:summary[k] for k in ['task_successes','task_total','succeeded_nodes','total_nodes']},ensure_ascii=False))
if __name__=='__main__':main()
