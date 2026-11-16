"""Trusted role mapping for the course's Markdown scenario definitions."""
import hashlib
import json
import re
import sqlite3
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from src.application import runs
from src.orchestration.checkpoints import CheckpointStore
from src.orchestration.models import AgentProfile, Conversation
from src.orchestration.registry import AgentRegistry
from src.orchestration.router import MessageRouter
from src.orchestration.tool_loop import CODER_TOOLS
from uuid import uuid4


PROFILES = {
    "software": {"lead": "supervisor", "dev": "coder", "qa": "verifier", "release": "coder"},
    "newsroom": {"chief_editor": "supervisor", "reporter": "coder", "fact_checker": "verifier", "editor": "coder"},
    "fund": {"fund_manager": "supervisor", "research": "coder", "risk": "verifier", "marketing": "coder"},
}


ROLE_TOOLS = {
    "supervisor": ("delegate_task",),
    "researcher": (),
    "coder": ("delegate_task", *CODER_TOOLS),
    "verifier": ("delegate_task", "run_python"),
}
DEFAULT_CONFIG_TOOLS = {
    "supervisor": ("delegate_task",),
    "researcher": (),
    "coder": ("read_file", "write_file", "update_file", "request_clarification"),
    "verifier": ("run_python",),
}


def _text(value, field, limit):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise ValueError(f"{field} must be nonempty text of at most {limit} characters")
    return value.strip()


def configured_tools(profile):
    role = profile["role"]
    tools = profile.get("tools", DEFAULT_CONFIG_TOOLS[role])
    if (not isinstance(tools, (list, tuple)) or any(not isinstance(tool, str) for tool in tools)
            or len(set(tools)) != len(tools) or set(tools) - set(ROLE_TOOLS[role])):
        raise ValueError(f"Invalid tools for {role}; permitted tools: {', '.join(ROLE_TOOLS[role]) or 'none'}")
    if role == "coder" and "write_file" not in tools:
        raise ValueError("A coder must be able to create its declared deliverables with write_file")
    return tuple(tools)


def load_config(path):
    """Read a bounded JSON roster; normalize permissions before persisting it."""
    def unique_fields(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate configuration key: {key}")
            result[key] = value
        return result

    with Path(path).open("rb") as stream:
        data = stream.read(65537)
    if len(data) > 65536:
        raise ValueError("Scenario config exceeds 64 KiB")
    try:
        config = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_fields)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError(f"Invalid UTF-8 scenario JSON: {exc}") from exc
    if not isinstance(config, dict) or set(config) != {"name", "agents"}:
        raise ValueError("Scenario config requires exactly name and agents")
    name = _text(config["name"], "name", 80)
    agents = config["agents"]
    if not isinstance(agents, list) or not 3 <= len(agents) <= 9:
        raise ValueError("A team needs 3 to 9 agents")
    roles = {}
    for agent in agents:
        required = {"id", "role", "title", "prompt"}
        if not isinstance(agent, dict) or set(agent) - {"tools"} != required:
            raise ValueError("Each agent requires id, role, title and prompt; tools is optional")
        actor, role = agent["id"], agent["role"]
        if (not isinstance(actor, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", actor)
                or actor in roles or re.fullmatch(r"(?:con|prn|aux|nul|com[0-9]|lpt[0-9])", actor)):
            raise ValueError("Agent IDs must be unique filesystem-safe lowercase identifiers")
        if not isinstance(role, str) or role not in ROLE_TOOLS or (actor in ROLE_TOOLS and actor != role):
            raise ValueError(f"Invalid role for {actor}; use supervisor, researcher, coder or verifier")
        roles[actor] = {"role": role, "title": _text(agent["title"], "title", 100),
                        "prompt": _text(agent["prompt"], "prompt", 4000),
                        "tools": list(configured_tools(agent))}
    kinds = [profile["role"] for profile in roles.values()]
    if kinds.count("supervisor") != 1 or kinds.count("verifier") != 1 or "coder" not in kinds:
        raise ValueError("A team needs one supervisor, one verifier and at least one coder")
    return name, roles


def _markdown_roles(data, scenario=None):
    if len(data) > 20000:
        raise ValueError("Scenario role file exceeds 20 KB")
    text = data.decode("utf-8-sig").replace("\r\n", "\n")
    rows = re.findall(r"^\|[ \t]*`(\w+)`[ \t]*\|[ \t]*([^|\n]+?)[ \t]*\|", text, re.MULTILINE)
    actors = {actor for actor, _ in rows}
    matches = [(name, mapping) for name, mapping in PROFILES.items()
               if (scenario is None or scenario == name) and actors == mapping.keys()]
    if not matches:
        return None
    name, mapping = matches[0]
    blocks = re.findall(
        r"^## [^\n]+?\((\w+)\)\s*\n\s*```text[ \t]*\n([\s\S]+?)\n```", text, re.MULTILINE)
    prompts = dict(blocks)
    if len(rows) != len(mapping) or len(blocks) != len(mapping) or prompts.keys() != mapping.keys():
        raise ValueError("Role titles and prompts must match the scenario roster")
    return name, {actor: {"role": mapping[actor], "title": _text(title, "title", 100),
                         "prompt": _text(prompts[actor], "prompt", 4000)} for actor, title in rows}


def load_roles(archive, scenario):
    with ZipFile(archive) as source:
        matches = []
        for entry in source.infolist():
            path = PurePosixPath(entry.filename)
            if path.name != "01_role_initialization.md" or "__MACOSX" in path.parts:
                continue
            with source.open(entry) as stream:
                match = _markdown_roles(stream.read(20001), scenario)
            if match:
                matches.append(match[1])
    if len(matches) != 1:
        raise ValueError("Expected one matching role initialization file in the archive")
    return matches[0]


def create_group(archive=None, scenario=None, *, config=None, roles_file=None):
    if sum(source is not None for source in (archive, config, roles_file)) != 1:
        raise ValueError("Choose exactly one of --config, --roles-file or --archive")
    if config is not None:
        if scenario is not None:
            raise ValueError("--scenario is not used with --config")
        scenario, roles = load_config(config)
    elif roles_file is not None:
        if Path(roles_file).suffix.lower() != ".md":
            raise ValueError("--roles-file requires a Markdown role initialization file")
        with Path(roles_file).open("rb") as stream:
            match = _markdown_roles(stream.read(20001), scenario)
        if not match:
            raise ValueError("Markdown roster does not match a supported course scenario")
        scenario, roles = match
    else:
        if scenario not in PROFILES:
            raise ValueError("--archive requires --scenario")
        roles = load_roles(archive, scenario)
    return _create_group(scenario, roles)


def start_from_settings(source_group_id):
    saved = runs.read_run_checkpoint(source_group_id)
    metadata = saved["metadata"]
    if not metadata.get("scenario_roles") or metadata.get("task") or metadata.get("group_origin"):
        raise ValueError("Select saved role settings from a team chat")
    return _create_group(metadata["scenario"], metadata["scenario_roles"])


def _create_group(scenario, roles):
    group_id = uuid4().hex
    registry = AgentRegistry()
    registry.register_human()
    for actor, profile in roles.items():
        registry.register(AgentProfile(actor, profile["role"]))
    router = MessageRouter(registry)
    group = router.create_conversation("human:user", Conversation(("human:user", *roles)))
    for actor in roles:
        router.create_conversation("human:user", Conversation(("human:user", actor), kind="direct"))
    workspace = runs.PROJECT_ROOT / "runs" / group_id
    workspace.mkdir(parents=True, exist_ok=False)
    store = CheckpointStore(workspace / "checkpoint.sqlite")
    store.save({"task_id": group_id, "phase": "safe", "nodes": [], "revisions": 0,
                "metadata": {"scenario_roles": roles, "scenario": scenario},
                "negotiation": {"conversation_id": group.id, "sessions": {}, "events": [],
                                "router": router.snapshot()}})
    return group_id, group.id


def list_groups():
    """List saved scenario groups, excluding their linked execution runs."""
    from src.application.messaging import list_conversations

    groups = []
    root = runs.PROJECT_ROOT / "runs"
    for path in root.glob("*/checkpoint.sqlite"):
        try:
            saved = runs.read_run_checkpoint(path.parent.name)
            metadata = saved.get("metadata", {})
            if not metadata.get("scenario_roles") or metadata.get("task") or metadata.get("group_origin"):
                continue
            group = next((row for row in list_conversations(path.parent.name)
                          if row["kind"] == "group"), None)
            if group:
                config = json.dumps([metadata["scenario"], metadata["scenario_roles"]], sort_keys=True)
                messages = saved["negotiation"]["router"]["messages"]
                title = next((" ".join(message["content"].split()) for message in messages
                              if message["sender_id"] == "human:user" and message["conversation_id"] == group["id"]),
                             "")
                groups.append({"id": path.parent.name, "name": metadata["scenario"],
                               "title": title, "updated_at": path.stat().st_mtime_ns,
                               "settings_key": hashlib.sha256(config.encode()).hexdigest(),
                               "conversation_id": group["id"], "members": group["member_ids"]})
        except (OSError, ValueError, sqlite3.Error):
            continue
    return sorted(groups, key=lambda group: (group["name"].casefold(), group["id"]))
