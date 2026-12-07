from src.observability.recorder import protocol_action, record_protocol_failure
import json
import re
import os
import hashlib
from pathlib import Path
from uuid import uuid4
from dataclasses import asdict

from src.llm.actions import ActionParseError, parse_action
from src.llm.client import ModelClient
from src.orchestration.context import model_history
from src.llm.hkgai import HKGAIEmptyResponse, HKGAIResponseTruncated
from src.orchestration.models import Action, Task, ToolResult


SYSTEM_PROMPT = """你是执行任务的 Agent。每次只返回一个 JSON 对象，不要 Markdown 或解释文字。
格式：{"name": "动作名称", "arguments": {}}
允许动作：
- read_file：arguments 必须包含字符串 path，读取任务工作目录中的文本文件。
- read_files：paths 为1至8个相对路径字符串组成的JSON数组，例如 {"paths":["app.py","README.md"]}；兼容包含该数组的JSON字符串。多个已声明输入优先一次读取，不重复读取未变化的文件。
- write_file：arguments 必须包含字符串 path 和 content；新建直接执行，覆盖已有文件须等待人工审批。
- run_python：arguments 必须包含字符串 path，执行已有 Python 文件。
- update_file：字符串 path/content，修改已有文件须等待人工审批。
- delete_file：字符串 path，必须等待人工审批。
- web_search：字符串 query，可选字符串 limit（1至10）。
- fetch_url：字符串 url，可选字符串 max_chars。
- git_commit：字符串 message，可选字符串 paths（JSON字符串数组或逗号分隔路径），实际提交前必须等待人工审批；与git_push分别批准。
- git_push：可选字符串 remote/branch，必须等待人工审批；不能自行批准。
- request_clarification：仅非空字符串question。遇到影响交付且无法从任务描述或输入判断的问题时提问，等待用户回答后继续。
- report_defect：字符串 path、command、expected、actual。报告已声明输入中的具体上游缺陷，附复现步骤、预期和实际结果；由调度器安排原文件所有者返工，不修改输入文件。不为内部文件归属或修复权限询问用户。
- finish：arguments 必须是空对象。只有交付完成才申请结束。
只使用运行时声明已授予的工具。只有本节点目标明确要求时才使用 Git 或联网工具；不要把提交Git或删除临时脚本作为隐含交付步骤。
交付与测试已完成时直接 finish。Git工具仅操作独立任务仓库，远端由运行时配置。
审批拒绝或工具失败时根据反馈调整；不要声称未执行的动作已经成功。
路径必须相对于当前任务工作目录。先查看工具执行结果，再决定下一步。
每次write_file只提交一个文件，先提交精简实现，再分别提交测试和说明；避免在一个JSON中拼接多份文件或冗长示例。
同一阶段的边界、随机对拍和交付单测放在同一脚本运行一次。
历史写入动作若含 content_omitted=true，是上下文压缩元数据，不是文件正文；不要复制为写入内容，需要查看文件时先 read_file。
测试先断言夹具准备成功：用于后续统计的 HTTP 写请求必须检查成功状态和返回标识，CLI 检查返回码或使用 check=True。预期拒绝的负例应断言拒绝；未确认前置成功时先修测试，不把统计差异直接上报为业务代码缺陷。
测试运行由可信运行器收集。pytest 夹具函数不得用 FunctionTestCase 包装；并发线程必须各自创建 Flask test_client，不能共用主线程的客户端。
结束时主程序会独立验收结果。"""


class JsonAgent:
    def __init__(self, client: ModelClient, max_format_retries: int = 1):
        if max_format_retries < 0:
            raise ValueError("max_format_retries 不能小于零")
        self.client = client
        self.max_format_retries = max_format_retries
        self.history = [{"role": "system", "content": SYSTEM_PROMPT}]
        self._task_id = None
        self.allowed_actions = None
        self.protocol_failures = []
        self.diagnostics_dir = None
        self.compact_observations = False

    def set_action_scope(self, tools):
        self.allowed_actions = frozenset(tools) | {"finish"}
        if "read_file" in self.allowed_actions and os.environ.get("AGENTLAB_BATCH_READS","1") == "1":
            self.allowed_actions = self.allowed_actions | {"read_files"}
        lines = []
        for line in SYSTEM_PROMPT.splitlines():
            if line.startswith("- ") and line[2:].partition("：")[0] not in self.allowed_actions:
                continue
            if "run_python" not in self.allowed_actions and line.startswith("同一阶段的边界"):
                continue
            lines.append(line)
        if "run_python" not in self.allowed_actions:
            lines.append(
                "本节点没有代码执行权限。通过阅读已声明的输入核对接口与文档，"
                "成功读取未变更的输入文件后使用已有内容，不要重复读取同一路径。"
                "读取相关输入后编写所有声明的交付文件并使用 finish；"
                "不要创建验证脚本或尝试运行命令，实际运行由具备执行权限的节点负责。"
            )
        self.history[0] = {"role": "system", "content": "\n".join(lines)}

    @protocol_action
    def next_action(self, task: Task, last_result: ToolResult | None) -> Action:
        if self._task_id is not None and self._task_id != task.id:
            raise ValueError("一个 JsonAgent 实例只能用于一个任务，防止上下文混用")
        first_observation = self._task_id is None
        self._task_id = task.id
        observation = {
            "task_id": task.id, "goal": task.goal, "status": task.status,
            "input_files": task.input_files, "output_files": task.output_files,
            "last_result": asdict(last_result) if last_result is not None else None,
        }
        if self.compact_observations and not first_observation:
            # First observation remains in speaker history. Keep each later tool
            # result intact without re-sending unchanged goals and path arrays.
            for field in ("goal", "input_files", "output_files"):
                del observation[field]
        self.history.append({"role": "user", "content": json.dumps(observation, ensure_ascii=False)})
        history_window = min(32, max(8, 2 * (len(task.input_files) + len(task.output_files) + 2)))
        format_failures = []
        response_retry = None
        while True:
            # Constrain the first response too, avoiding a repair round for
            # multiple JSON objects or explanatory prose from the gateway.
            complete = (self.client.complete_json if callable(getattr(type(self.client), "complete_json", None))
                        else self.client.complete)
            if isinstance(response_retry, HKGAIResponseTruncated):
                complete = getattr(self.client, "retry_truncated_json",
                                   getattr(self.client, "complete_json", complete))
            elif response_retry is not None:
                complete = getattr(self.client, "complete_json", complete)
            try:
                response = complete(model_history(self.history, history_window))
            except (HKGAIEmptyResponse, HKGAIResponseTruncated) as exc:
                if response_retry is not None:
                    raise type(exc)(f"{exc}（已重试一次）") from None
                response_retry = exc
                reason = "被截断" if isinstance(exc, HKGAIResponseTruncated) else "为空"
                self.history.append({"role": "user", "content": (
                    f"上一响应{reason}，未执行任何动作。只返回一个完整且简短的 JSON 动作。"
                    "根据已有工具结果继续，已完成的操作不需要重新执行。"
                    "如果要写代码，先写当前子任务的最小可用实现，缩短注释和示例，"
                    "将独立文件留到后续动作，不要在同一响应生成多份交付物。"
                )})
                continue
            self.history.append({"role": "assistant", "content": response})
            try:
                # Accept a single JSON fence as transport formatting. The
                # same strict parser still rejects extra or unsafe actions.
                candidate = response
                if isinstance(candidate, str):
                    candidate = candidate.strip().lstrip("\ufeff").strip()
                    fenced = re.fullmatch(r"```(?:json)?[ \t]*\r?\n([\s\S]*?)\r?\n```", candidate, re.I)
                    if fenced:
                        candidate = fenced.group(1)
                action = parse_action(candidate)
                if self.allowed_actions is not None and action.name not in self.allowed_actions:
                    raise ActionParseError(f"本节点未获授权的动作：{action.name}")
                return action
            except ActionParseError as exc:
                record_protocol_failure(response, exc, len(format_failures))
                from src.observability.redaction import redact
                text=redact(response)
                failure={'task_id':task.id,'retry':len(format_failures),'error':str(exc),
                         'response':text[:131072],'response_sha256':hashlib.sha256(text.encode()).hexdigest(),
                         'truncated':len(text)>131072,'invalid_fields':[]}
                try:
                    parsed=json.loads(candidate)
                    if isinstance(parsed,dict) and isinstance(parsed.get('arguments'),dict):
                        failure['invalid_fields']=[{'field':'arguments.'+key,'type':type(value).__name__} for key,value in parsed['arguments'].items() if not isinstance(value,str)]
                except (ValueError,TypeError):pass
                self.protocol_failures.append(failure)
                if self.diagnostics_dir is not None:
                    try:
                        directory=Path(self.diagnostics_dir);directory.mkdir(parents=True,exist_ok=True)
                        path=directory/(uuid4().hex+'.json')
                        path.write_text(json.dumps(failure,ensure_ascii=False,indent=2),encoding='utf-8')
                        failure['file']=str(path)
                    except OSError as io_error:failure['storage_error']=type(io_error).__name__
                format_failures.append(str(exc))
                if len(format_failures) > self.max_format_retries:
                    details = "；".join(dict.fromkeys(format_failures))
                    raise ActionParseError(f"动作解析失败，格式重试次数已用完：{details}") from exc
                guidance = (
                    " 可用动作：" + ", ".join(sorted(self.allowed_actions)) + "。"
                    if self.allowed_actions is not None else ""
                )
                self.history.append({
                    "role": "user",
                    "content": f"格式校验失败：{exc}。请修正并重新返回一个合法动作；尚未执行任何工具。{guidance}",
                })
