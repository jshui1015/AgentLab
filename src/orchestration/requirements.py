"""Validation for planning-time traceability back to user intent."""

import re

from src.orchestration.source_policy import drop_implicit_source_counts


_REQUIREMENT_ID = re.compile(r"R[1-9]\d*\Z")
_ORIGINS = {"user_request", "clarification", "inference"}


def _clarification_answers(clarifications):
    answers = []
    for item in clarifications or ():
        if isinstance(item, dict):
            answer = item.get("answer")
            if isinstance(answer, str) and answer.strip():
                answers.append(answer)
        elif isinstance(item, str) and item.strip():
            answers.append(item)
    return answers


def append_inferred_requirement(ledger, requirement, acceptance_criterion):
    if not isinstance(ledger, list):
        return
    known_ids = {row.get("id") for row in ledger if isinstance(row, dict)}
    index = 1
    while f"R{index}" in known_ids:
        index += 1
    ledger.append({
        "id": f"R{index}",
        "requirement": requirement,
        "origin": "inference",
        "source_quote": "",
        "critical": False,
        "acceptance_criteria": [acceptance_criterion],
        "material_assumption": False,
    })


def validate_requirement_ledger(plan, nodes, user_request, clarifications=()):
    ledger = plan.get("requirement_ledger")
    if not isinstance(ledger, list) or not ledger or len(ledger) > 64:
        raise ValueError("计划必须包含 1 至 64 条 requirement_ledger 需求追踪记录")

    criteria = {criterion for node in nodes for criterion in node.acceptance_criteria}
    mapped_criteria = set()
    seen = set()
    answers = _clarification_answers(clarifications)
    source_count_request = "\n".join((user_request or "", *answers))
    has_user_requirement = False

    # IDs only identify ledger rows; no other plan field refers to them. Repair
    # harmless zero-based or duplicate numbering without relaxing provenance.
    for index, row in enumerate(ledger, 1):
        if isinstance(row, dict):
            row["id"] = f"R{index}"

    for row in ledger:
        required = {
            "id", "requirement", "origin", "source_quote", "critical",
            "acceptance_criteria", "material_assumption",
        }
        if not isinstance(row, dict):
            raise ValueError("requirement_ledger 条目必须是对象")
        if set(row) != required:
            missing = sorted(required - set(row))
            extra = sorted(set(row) - required)
            raise ValueError(
                "requirement_ledger 条目字段不正确；缺少="
                + ", ".join(missing) + "；多余=" + ", ".join(extra)
                + "。source_quote只能是原始用户请求或用户澄清答复中的连续原文，"
                  "不能引用生成的goal或验收条件；推断项须使用origin=inference并将source_quote置空。"
            )
        requirement_id = row["id"]
        if (not isinstance(requirement_id, str) or not _REQUIREMENT_ID.fullmatch(requirement_id)
                or requirement_id in seen):
            raise ValueError("requirement_ledger 的 id 必须唯一且格式为 R1、R2…")
        seen.add(requirement_id)
        if (not isinstance(row["requirement"], str) or not row["requirement"].strip()
                or not isinstance(row["source_quote"], str)):
            raise ValueError(f"{requirement_id} 的需求描述或来源引文无效")
        if not isinstance(row["origin"], str) or row["origin"] not in _ORIGINS:
            raise ValueError(f"{requirement_id} 的 origin 必须是 user_request、clarification 或 inference")
        if type(row["critical"]) is not bool or type(row["material_assumption"]) is not bool:
            raise ValueError(f"{requirement_id} 的 critical/material_assumption 必须为布尔值")

        quote = row["source_quote"]
        if row["origin"] == "user_request":
            has_user_requirement = True
            if not quote or quote not in user_request:
                raise ValueError(
                    f"{requirement_id} 的 source_quote 不是原始用户请求中的精确子串；"
                    "不能引用生成的goal或验收条件。请复制请求中的连续原文，"
                    "或将该需求标记为origin=inference并清空source_quote。"
                )
        elif row["origin"] == "clarification":
            if not quote or not any(quote in answer for answer in answers):
                raise ValueError(
                    f"{requirement_id} 的 source_quote 不是用户澄清答复中的精确子串；"
                    "不能引用助手提问或生成的goal。请复制用户答复中的连续原文，"
                    "或将该需求标记为origin=inference并清空source_quote。"
                )
        elif quote:
            raise ValueError(f"{requirement_id} 的推断需求不能伪装成用户原文")

        if row["material_assumption"] and row["origin"] != "clarification":
            raise ValueError(
                f"{requirement_id} 是未澄清的高影响假设；应先向用户确认，不能据此启动实现"
            )
        references = row["acceptance_criteria"]
        if (not isinstance(references, list) or not references
                or any(not isinstance(item, str) for item in references)):
            raise ValueError(f"{requirement_id} 必须关联计划中的至少一条精确验收条件")
        references = [
            drop_implicit_source_counts(item, source_count_request) for item in references
        ]
        if any(item not in criteria for item in references):
            raise ValueError(f"{requirement_id} 必须关联计划中的至少一条精确验收条件")
        row["acceptance_criteria"] = references
        mapped_criteria.update(references)

    if user_request and not has_user_requirement:
        raise ValueError("requirement_ledger 必须追踪至少一条原始用户需求")
    missing = sorted(criteria - mapped_criteria)
    if len(ledger) + len(missing) > 64:
        raise ValueError("补齐推断验收条件后，requirement_ledger 不能超过 64 项")
    for criterion in missing:
        append_inferred_requirement(
            ledger,
            f"Plan-implied acceptance criterion: {criterion}",
            criterion,
        )
    return tuple(ledger)
