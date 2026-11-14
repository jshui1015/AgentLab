"""Subprocess fixture: real CLI/Graph/tools, deterministic model responses."""
import json
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.application import runs
from src.cli.app import main
from src.config import Settings
from src.agents.json_agent import JsonAgent
from src.llm.scripted import ScriptedClient
from src.tools.git import GitTools
from src.orchestration.checkpoints import CheckpointStore

root, remote = Path(sys.argv[1]), sys.argv[2]
runs.PROJECT_ROOT = root
args = sys.argv[3:]
plan = json.dumps({"subtasks": [
    {"id": "code", "goal": "创建报告、提交并推送", "capability": "coder", "dependencies": [],
     "inputs": [], "outputs": ["report.md"], "acceptance_criteria": ["报告存在"]},
    {"id": "verify", "goal": "验收报告", "capability": "verifier", "dependencies": ["code"],
     "inputs": ["report.md"], "outputs": [], "acceptance_criteria": ["正确"]}]})
accept = '{"name":"accept_task","arguments":{}}'
first = args[0] == "run"
role_responses = [[plan] if first else [], [], [accept], [accept]]
fresh_execution = first or (root / "interrupt_before_negotiation").exists()
actions = ([json.dumps({"name": "write_file", "arguments": {"path": "report.md", "content": "hello"}}),
            json.dumps({"name": "git_commit", "arguments": {"message": "report", "paths": "report.md"}}),
            json.dumps({"name": "git_push", "arguments": {"remote": "origin", "branch": "main"}})] if fresh_execution else [])
actions += ['{"name":"finish","arguments":{}}']

clarifying = (root / "clarification_mode").exists()
if clarifying:
    definition = json.loads(plan)
    definition["subtasks"][0].update(goal="读取销量；并列时询问排序规则", inputs=["sales.txt"])
    definition["subtasks"][1]["inputs"] = ["sales.txt", "report.md"]
    plan = json.dumps(definition)
    role_responses = [[plan] if first else [], [], [accept], [accept]]
    actions = ([json.dumps({"name":"read_file","arguments":{"path":"sales.txt"}}),
                json.dumps({"name":"request_clarification","arguments":{"question":"销量并列时如何排序？"}})] if first else
               [json.dumps({"name":"write_file","arguments":{"path":"report.md","content":"图书 7\n文具 7\n"}}),
                '{"name":"finish","arguments":{}}'])

if args[0] == "resume" and not clarifying:
    checkpoint_path = root / "runs" / args[args.index("--run-id") + 1] / "checkpoint.sqlite"
    continuation = CheckpointStore(checkpoint_path, initialize=False).load().get("continuations", {}).get("code", {})
    if continuation.get("pending", {}).get("action", {}).get("name") == "git_commit":
        actions = [json.dumps({"name":"git_push","arguments":{"remote":"origin","branch":"main"}}),
                   '{"name":"finish","arguments":{}}']


def create(*_):
    if role_responses:
        client = ScriptedClient(role_responses.pop(0))
        if len(role_responses) == 1:
            original = client.complete
            def negotiation_messages(messages):
                (root / "last_negotiation_prompt.json").write_text(json.dumps(messages), encoding="utf-8")
                return original(messages)
            client.complete = negotiation_messages
        return JsonAgent(client)
    client = ScriptedClient(actions)
    complete = client.complete
    def recording(messages):
        if clarifying and not first and not (root / "answer_seen.txt").exists():
            observation = json.loads(messages[-1]["content"])
            assert observation["last_result"]["output"] == "销量相同时按品类名称排序"
            (root / "answer_seen.txt").write_text("delivered")
        (root / "last_coder_prompt.json").write_text(json.dumps(messages), encoding="utf-8")
        return complete(messages)
    client.complete = recording
    return JsonAgent(client)


original_save = CheckpointStore.save

def checkpoint(store, payload):
    original_save(store, payload)
    if first and (root / "interrupt_before_negotiation").exists() and payload["phase"] == "safe":
        raise KeyboardInterrupt()


original_push = GitTools.push

def push(self, *args, **kwargs):
    with (root / "push_calls.txt").open("a") as stream:
        stream.write("push\n")
    if (root / "interrupt_push").exists():
        raise KeyboardInterrupt()
    return original_push(self, *args, **kwargs)


with patch.object(runs, "load_settings", return_value=Settings(provider="hkgai", api_key="test-only", git_remote=remote)), \
     patch.object(runs, "create_agent", side_effect=create), \
     patch.object(runs, "verify_with_agent", return_value={"success": True}), \
     patch.object(GitTools, "push", push), \
     patch.object(CheckpointStore, "save", checkpoint):
    raise SystemExit(main(args))
