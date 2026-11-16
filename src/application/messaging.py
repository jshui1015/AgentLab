"""Run-scoped, human-authorized messaging for CLI and future UI."""
import sqlite3
from contextlib import contextmanager

from src.application.runs import get_run_workspace, read_run_checkpoint
from src.orchestration.checkpoints import CheckpointStore
from src.orchestration.models import AgentProfile, Message, to_record
from src.orchestration.registry import AgentRegistry
from src.orchestration.router import MessageRouter

CLI_HUMAN = "human:user"


def _require_cli_actor(actor_id):
    if actor_id != CLI_HUMAN:
        raise ValueError("当前 CLI 只能使用 human:user 身份")


def _restore_router(saved):
    negotiation = saved.get("negotiation")
    if not isinstance(negotiation, dict) or not isinstance(negotiation.get("router"), dict):
        raise ValueError("该运行没有可用的消息路由快照")
    state = negotiation["router"]
    try:
        conversations, messages = state["conversations"], state["messages"]
        if not isinstance(conversations, list) or not isinstance(messages, list):
            raise ValueError("会话和消息必须为数组")
        members = set()
        for record in conversations:
            ids = record["member_ids"]
            if not isinstance(ids, list) or not all(isinstance(member, str) and member.strip() for member in ids):
                raise ValueError("会话成员格式无效")
            members.update(ids)
        registry = AgentRegistry()
        for member in sorted(members):
            if member.startswith("human:"):
                registry.register_human(member)
            else:
                registry.register(AgentProfile(member, member))
        router = MessageRouter(registry)
        router.restore(state)
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise ValueError("消息路由快照损坏：" + str(exc)) from exc
    if CLI_HUMAN not in members:
        raise ValueError("该运行没有 human:user 会话；旧运行不会自动迁移，请启动新任务")
    return router


def list_conversations(run_id: str, actor_id: str = CLI_HUMAN) -> list[dict]:
    _require_cli_actor(actor_id)
    router = _restore_router(read_run_checkpoint(run_id))
    return [to_record(conversation) for conversation in router.conversations(actor_id)]


def list_visible_messages(run_id: str, actor_id: str, conversation_id: str) -> list[dict]:
    _require_cli_actor(actor_id)
    router = _restore_router(read_run_checkpoint(run_id))
    return [to_record(message) for message in router.history(actor_id, conversation_id)]


def send_message(run_id: str, actor_id: str, conversation_id: str,
                 recipient_ids: tuple[str, ...], content: str) -> dict:
    _require_cli_actor(actor_id)
    if (not isinstance(recipient_ids, (tuple, list)) or not recipient_ids
            or not all(isinstance(recipient, str) and recipient.strip() for recipient in recipient_ids)):
        raise ValueError("必须显式指定非空的接收者列表")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("消息不能为空")
    with edit_router(run_id) as (saved, router):
        message = router.send(actor_id, Message(conversation_id=conversation_id,
            sender_id=actor_id, recipient_ids=tuple(recipient_ids), content=content,
            kind="text", task_id=run_id))
    return to_record(message)


@contextmanager
def edit_router(run_id):
    """Mutate the router and its associated checkpoint metadata under one lease."""
    saved = read_run_checkpoint(run_id)
    if saved["phase"] != "safe":
        raise ValueError("当前检查点不安全，不能写入消息；请先核查运行状态")
    _restore_router(saved)  # Fail clearly for historical runs without human membership.
    workspace = get_run_workspace(run_id)
    path = workspace / "checkpoint.sqlite"
    for candidate in (path, path.with_suffix(".lock"), workspace / "checkpoint.sqlite-wal",
                      workspace / "checkpoint.sqlite-shm", workspace / "checkpoint.sqlite-journal"):
        if candidate.is_symlink() or candidate.resolve().parent != workspace:
            raise ValueError("检查点及其附属文件不能是符号链接或越出运行目录")
    store = CheckpointStore(path, initialize=False)
    try:
        with store.lease():
            # Reload after acquiring the same lock used by Graph; preserve all
            # task state, negotiation decisions and tool continuations verbatim.
            saved = read_run_checkpoint(run_id)
            if saved["phase"] != "safe":
                raise ValueError("当前检查点不安全，不能写入消息；请先核查运行状态")
            router = _restore_router(saved)
            yield saved, router
            saved["negotiation"]["router"] = router.snapshot()
            saved.pop("version", None)
            store.save(saved)
    except sqlite3.Error as exc:
        raise ValueError("无法保存消息：检查点损坏、被占用或不可写") from exc
