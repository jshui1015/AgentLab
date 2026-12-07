"""Conservative short plans for explicit, self-contained algorithm tasks."""
import json
import re
import os
from pathlib import Path

from src.orchestration.plan_validation import raise_validation_errors


def short_plan(task):
    constraints = getattr(task, "planning", None)
    if constraints is not None:
        constraints = validate_planning(constraints)
        if (constraints['scope'] != 'single_coder' or constraints['needs_research']
                or set(constraints['required_roles']) - {'coder', 'verifier'}
                or constraints['required_dependencies'] or constraints['requires_separate_deliverables']
                or constraints['file_owners']):
            return None
    if task.permission_policy:
        return None
    document = bool(constraints and constraints['scope']=='single_coder' and task.output_files and all(Path(path).suffix.lower() in {'.md','.txt'} for path in task.output_files) and os.environ.get('AGENTLAB_DOC_SHORT_PLAN','1')=='1')
    if ((not any(Path(path).suffix.lower() == '.py' for path in task.output_files) and not document)
            or len(task.output_files) > 6 or len(task.input_files) > 4):
        return None
    if constraints is None and not re.search(r'\b(?:dijkstra|fibonacci|minheap|maxheap|heap)\b|最小堆|最大堆|斐波那契|迪杰斯特拉|迪克斯特拉', task.goal, re.I):
        return None
    if re.search(r'\bresearcher\b|研究员|研究代理|调研节点|显式依赖|比较|对比|负权|负环', task.goal, re.I):
        return None
    if re.search(r'https?://|联网|搜索|实时|爬取|抓取|下载|部署|推送|多模块|多服务|数据库|前端|界面|\b(?:github|gradio|flask|django|httpserver|threadinghttpserver|website|deployment|deploy|frontend|html|web app|web application)\b', task.goal, re.I):
        return None
    criteria = [
        '满足原始输入、行为和交付要求，按声明生成全部产物，不增加未要求的性能门槛',
        '针对当前输入和原始要求独立核对；代码任务真实执行测试；不通过未执行或失败的测试',
    ]
    request = getattr(task, "original_user_request", "") or task.goal
    return json.dumps({'requirement_ledger': [{
        'id': 'R1', 'requirement': request, 'origin': 'user_request',
        'source_quote': request, 'critical': True, 'acceptance_criteria': criteria,
        'material_assumption': False,
    }], 'subtasks': [
        {'id': 'implement', 'goal': task.goal, 'capability': 'coder', 'dependencies': [],
         'inputs': list(task.input_files), 'outputs': list(task.output_files),
         'acceptance_criteria': [criteria[0]]},
        {'id': 'verify', 'goal': ('独立读取输入与文档，核对原始要求、计算及交付完整性。无需生成未要求的代码。' if document else '独立验收本任务的全部交付物，核对原要求、边界情况、随机对拍和交付测试套件；在同一脚本一次运行。'),
         'capability': 'verifier', 'dependencies': ['implement'],
         'inputs': list(dict.fromkeys((*task.input_files, *task.output_files))), 'outputs': [],
         'acceptance_criteria': [criteria[1]]}
    ]}, ensure_ascii=False)


def validate_planning(value):
    if not isinstance(value, dict) or set(value) - {'scope', 'required_roles', 'required_dependencies', 'requires_separate_deliverables', 'file_owners', 'needs_research'}:
        raise ValueError('planning 字段不正确')
    result = dict(scope='uncertain', required_roles=[], required_dependencies=[], requires_separate_deliverables=False, file_owners={}, needs_research=False)
    result.update(value)
    roles = {'researcher', 'coder', 'verifier'}
    if result['scope'] not in ('single_coder', 'multi_stage', 'uncertain'):
        raise ValueError('planning.scope 不正确')
    if not isinstance(result['required_roles'], list) or any(not isinstance(r, str) or r not in roles for r in result['required_roles']):
        raise ValueError('planning.required_roles 不正确')
    for key in ('needs_research', 'requires_separate_deliverables'):
        if type(result[key]) is not bool:
            raise ValueError('planning.' + key + ' 必须为布尔值')
    if not isinstance(result['required_dependencies'], list):
        raise ValueError('planning.required_dependencies 必须为数组')
    for dep in result['required_dependencies']:
        if (not isinstance(dep, dict) or set(dep) != {'upstream_role', 'downstream_role'}
                or any(not isinstance(r, str) or r not in roles for r in dep.values())
                or dep['upstream_role'] == dep['downstream_role']):
            raise ValueError('planning 依赖不正确')
    owners = result['file_owners']
    if not isinstance(owners, dict) or any(not isinstance(k, str) or not isinstance(v, str) or not v for k,v in owners.items()):
        raise ValueError('planning.file_owners 必须映射文件到节点 ID')
    from src.orchestration.artifacts import artifact_paths
    artifact_paths(list(owners))
    return result


def preserve_analysis_dependency(constraints, request):
    """Preserve explicit analysis-before-implementation even if intent omitted it."""
    result = validate_planning(constraints)
    if not re.search(
        r"(?:先|首先)[^。！？]{0,20}(?:比较|对比|评估|调研)[\s\S]{1,300}?"
        r"(?:再|然后|随后)[^。！？]{0,24}(?:根据|依据|基于|按照)"
        r"[^。！？]{0,50}(?:实现|编写|开发)",
        request,
    ):
        return result
    dependency = {"upstream_role": "researcher", "downstream_role": "coder"}
    result["scope"] = "multi_stage"
    result["required_roles"] = list(dict.fromkeys([*result["required_roles"], "researcher", "coder"]))
    if dependency not in result["required_dependencies"]:
        result["required_dependencies"] = [*result["required_dependencies"], dependency]
    return result


def validate_collaboration(nodes, constraints):
    if constraints is None:
        return
    errors = []
    constraints = validate_planning(constraints)
    by_id = {n.id: n for n in nodes}
    roles = {n.assigned_agent_id for n in nodes}
    if set(constraints['required_roles']) - roles:
        errors.append('规划缺少要求的角色：' + ', '.join(sorted(set(constraints['required_roles']) - roles)))
    for dep in constraints['required_dependencies']:
        downstream = [n for n in nodes if n.assigned_agent_id == dep['downstream_role']]
        if not downstream or any(not any(by_id[d].assigned_agent_id == dep['upstream_role'] for d in n.dependencies) for n in downstream):
            errors.append('规划缺少直接阶段依赖：' + str(dep))
    coders = [n for n in nodes if n.assigned_agent_id == 'coder']
    if constraints['requires_separate_deliverables']:
        if len(coders) < 2 or any(not set(n.output_files).difference(*(set(other.output_files) for other in coders if other.id != n.id)) for n in coders):
            errors.append('分开交付需要至少两个 Coder，各有独占产物')
    for path, owner in constraints['file_owners'].items():
        if owner not in by_id or by_id[owner].assigned_agent_id != 'coder' or path not in by_id[owner].output_files or any(path in n.output_files for n in nodes if n.id != owner):
            errors.append('文件归属不符合要求：' + path + ' -> ' + owner)
    raise_validation_errors(errors)
