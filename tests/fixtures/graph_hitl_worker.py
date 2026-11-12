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
