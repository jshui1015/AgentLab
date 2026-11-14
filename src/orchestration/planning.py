"""Conservative short plans for explicit, self-contained algorithm tasks."""
import json
import re
from pathlib import Path


def short_plan(task):
    if task.permission_policy:
        return None
    if (not any(Path(path).suffix.lower() == '.py' for path in task.output_files)
            or len(task.output_files) > 6 or len(task.input_files) > 4):
        return None
    if not re.search(r'\b(?:dijkstra|fibonacci|minheap|maxheap|heap)\b|最小堆|最大堆|斐波那契|迪杰斯特拉|迪克斯特拉', task.goal, re.I):
        return None
    if re.search(r'https?://|联网|搜索|实时|爬取|抓取|下载|部署|推送|多模块|多服务|数据库|前端|界面|\b(?:github|gradio|flask|django)\b', task.goal, re.I):
        return None
    return json.dumps({'subtasks': [
        {'id': 'implement', 'goal': task.goal, 'capability': 'coder', 'dependencies': [],
         'inputs': list(task.input_files), 'outputs': list(task.output_files),
         'acceptance_criteria': ['满足任务规定的接口、算法行为和边界条件；按声明交付实现、配套测试与说明，不增加未要求的性能门槛']},
        {'id': 'verify', 'goal': '独立验收本任务的全部交付物，核对原要求、边界情况、随机对拍和交付测试套件；在同一脚本一次运行。',
         'capability': 'verifier', 'dependencies': ['implement'],
         'inputs': list(dict.fromkeys((*task.input_files, *task.output_files))), 'outputs': [],
         'acceptance_criteria': ['针对当前输入和原始要求独立核对；代码任务真实执行测试；不通过未执行或失败的测试']}
    ]}, ensure_ascii=False)
