"""Persistent free-form HKGAI conversations shared by terminal and future UI."""
from pathlib import Path
from contextlib import closing
import json
import sqlite3
import re
from uuid import uuid4

from src.config import load_settings
from src.llm.hkgai import HKGAIClient
from src.orchestration.checkpoints import CheckpointStore

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MAX_MESSAGE_CHARS = 16000
MAX_CONTEXT_CHARS = 64000
MAX_CONTEXT_TURNS = 20
SYSTEM_PROMPT = """你是 AgentLab 的对话助手，以自然语言回答用户并结合对话上下文，默认使用用户的语言。
可以解释概念、讨论方案、编写示例和回答追问。普通回答不要强制输出 JSON 动作。
当前聊天通道不调用工具，不能声称已经读取项目、联网搜索、执行代码、修改文件或完成审批。
用户需要实际执行项目任务时，说明可以用 /run tasks/xxx.json 启动现有任务配置，
或在另一个终端用 python -m src.cli.app run --task tasks/xxx.json。
只有已存在的任务配置才能执行；缺少配置时先帮助澄清需求，不伪造已运行的结果。
不要向用户索取 API 密钥，模型配置由本地运行时管理。"""


def _client():
    settings = load_settings(PROJECT_ROOT)
    from src.orchestration.runtime import create_agent
    if settings.provider not in {"hkgai", "deepseek"}:
        raise ValueError("聊天需要 LLM_PROVIDER=hkgai 或 deepseek 及对应密钥配置")
    return create_agent(settings.provider, settings).client


def _session_path(session_id):
    if not isinstance(session_id, str) or not re.fullmatch(r"[0-9a-f]{32}", session_id):
        raise ValueError("会话ID必须是32位小写十六进制字符串")
    root = (PROJECT_ROOT / "runs" / "chats").resolve()
    path = (root / session_id).resolve()
    if path.parent != root:
        raise ValueError("会话目录越出 chats 目录")
    return path / "conversation.sqlite"


def _load(store, session_id):
    try:
        record = store.load()
    except (sqlite3.Error, json.JSONDecodeError) as exc:
        raise ValueError("无法读取聊天历史：记录已损坏或不可访问") from exc
    messages = record.get("messages")
    if record.get("kind") != "chat" or record.get("session_id") != session_id:
        raise ValueError("会话记录与会话ID不匹配")
    if (not isinstance(messages, list) or len(messages) % 2
            or any(not isinstance(m, dict) or m.get("role") != ("user" if i % 2 == 0 else "assistant")
                   or not isinstance(m.get("content"), str) for i, m in enumerate(messages))):
        raise ValueError("会话历史格式损坏")
    return record


def _append_event(record, request_id, role, content, kind):
    from datetime import datetime,timezone
    timeline=record.setdefault('timeline',[])
    identity=request_id+':'+(kind if kind.startswith('ack:') else role)
    if any(m['id']==identity for m in timeline):return
    timeline.append({'id':identity,'request_id':request_id,'role':role,'content':content,
        'kind':kind,'sequence':max((m['sequence'] for m in timeline),default=-1)+1,
        'created_at':datetime.now(timezone.utc).isoformat()})


def history_messages(record):
    """Project persisted turns consistently for the chat and transcript."""
    if 'timeline' in record:
        rejected={t['id'] for t in record.get('turns',[]) if t.get('rejected')}
        return [dict(m) for m in record['timeline'] if m['request_id'] not in rejected]
    if 'turns' not in record:return [m.copy() for m in record['messages']]
    return [message for turn in record['turns'] if not turn.get('rejected') for message in (
        {'role':'user','content':turn['user']},
        {'role':'assistant','content':turn['reply'] if turn['reply'] is not None else 'Working on this request…'})]


class ChatSession:
    """One conversation. Each completed turn is saved atomically under a lock."""
    def __init__(self, session_id, store, client):
        self.session_id, self.store, self._client = session_id, store, client

    @property
    def client(self):
        # Opening a saved run for review never requires a model key.
        if self._client is None:
            self._client = _client()
        return self._client

    def history(self):
        record=_load(self.store,self.session_id)
        return history_messages(record)

    def acknowledge(self,message_id,run_id):
        with self.store.lease():
            record=_load(self.store,self.session_id)
            turn=next((t for t in record.get('turns',[]) if t['id']==message_id),None)
            if not turn:return
            text='任务已启动，我会在完成验收后提供成果。' if re.search(r'[\u3400-\u9fff]',turn['user']) else 'Work has started. I will share the result after verification.'
            _append_event(record,message_id,'assistant',text,'ack:'+run_id)
            event=next(m for m in record['timeline'] if m['id']==message_id+':ack:'+run_id)
            event['run_id']=run_id
            self.store.save(record)

    def clear(self):
        with self.store.lease():
            record = _load(self.store, self.session_id)
            record["messages"] = []
            record["turns"] = []
            record["timeline"] = []
            record.pop("pending_input_request", None)
            self.store.save(record)

    def reply(self, text):
        return self.respond(text, self.client.complete, SYSTEM_PROMPT)

    def respond(self, text, responder, system_prompt, *, message_id=None):
        """Commit a complete turn from an application-owned responder."""
        if not isinstance(text, str) or not text.strip():
            raise ValueError("消息不能为空")
        text = text.strip()
        if len(text) > MAX_MESSAGE_CHARS:
            raise ValueError(f"单条消息不能超过 {MAX_MESSAGE_CHARS} 个字符")
        with self.store.lease():
            record = _load(self.store, self.session_id)
            history = record["messages"]
            turns=record.setdefault('turns',[{'id':'legacy:'+str(i),'user':history[i]['content'],'reply':history[i+1]['content']} for i in range(0,len(history),2)])
            turn_id=message_id or uuid4().hex
            existing=next((t for t in turns if t['id']==turn_id),None)
            if existing:
                if existing['user']!=text:raise ValueError('Turn ID is bound to different content')
                if existing['reply'] is not None:return existing['reply']
                raise ValueError('This turn is already running')
            # Migrate legacy transcripts once. Old completion timestamps are
            # unknown, so retain their original order rather than invent times.
            if 'timeline' not in record:
                record['timeline']=[{'role':role,'content':content,'id':t['id']+':'+role,
                    'request_id':t['id'],'sequence':i*2+j,'created_at':None,'kind':'legacy'}
                    for i,t in enumerate(turns) if not t.get('rejected')
                    for j,(role,content) in enumerate((('user',t['user']),('assistant',t['reply']))) if content is not None]
            turns.append({'id':turn_id,'user':text,'reply':None})
            _append_event(record,turn_id,'user',text,'request')
            self.store.save(record)
            # Send only complete recent turns; retain the full transcript on disk.
            recent, size = [], len(text) + len(system_prompt)
            for i in range(len(history) - 2, max(-1, len(history) - MAX_CONTEXT_TURNS * 2 - 1), -2):
                pair = history[i:i + 2]
                pair_size = sum(len(m["content"]) for m in pair)
                if size + pair_size > MAX_CONTEXT_CHARS:
                    break
                recent[0:0] = pair
                size += pair_size
            user = {"role": "user", "content": text}
            messages = [{"role": "system", "content": system_prompt},
                        *(m.copy() for m in recent), user.copy()]
        # Model/tool execution must not hold the transcript lease: progress
        # questions and durable change requests can arrive while a task runs.
        try:
            answer = responder(messages)
            if not isinstance(answer,str) or not answer.strip():raise ValueError("模型未返回有效回复")
        except Exception:
            with self.store.lease():
                failed=_load(self.store,self.session_id)
                for turn in failed.get('turns',[]):
                    if turn['id']==turn_id:turn['rejected']=True
                failed['messages']=[m for t in failed.get('turns',[]) if t['reply'] is not None and not t.get('rejected') for m in ({'role':'user','content':t['user']},{'role':'assistant','content':t['reply']})]
                self.store.save(failed)
            raise
        answer = answer.strip()
        with self.store.lease():
            record = _load(self.store, self.session_id)
            pending=record.get("pending_task") or {}
            if (pending.get('owner_message_id')==message_id if pending.get('owner_message_id') else pending.get('user')==text):
                record.pop("pending_task", None)
            # Preserve turns completed by other requests during this response.
            for turn in record['turns']:
                if turn['id']==turn_id:turn['reply']=answer
            _append_event(record,turn_id,'assistant',answer,'response')
            record["messages"] = [m for t in record['turns'] if t['reply'] is not None and not t.get('rejected') for m in (
                {'role':'user','content':t['user']},{'role':'assistant','content':t['reply']})]
            self.store.save(record)
        return answer



def list_recent_sessions(limit=20, *, include_timestamp=False):
    """List saved conversations without creating sessions or contacting the model."""
    root = PROJECT_ROOT / "runs" / "chats"
    if not root.is_dir():
        return []
    candidates = []
    for folder in root.iterdir():
        if not re.fullmatch(r"[0-9a-f]{32}", folder.name):
            continue
        try:
            path = _session_path(folder.name)
            if folder.is_symlink() or path.is_symlink() or path.resolve() != path:
                continue
            candidates.append((path.stat().st_mtime_ns, folder.name, path))
        except (OSError, ValueError):
            continue
    sessions = []
    for updated_at, session_id, path in sorted(candidates, reverse=True):
        try:
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                row = db.execute("SELECT payload FROM checkpoints WHERE id=1").fetchone()
            record = json.loads(row[0]) if row else {}
            if (record.get("kind"), record.get("session_id")) != ("chat", session_id):
                continue
            title = next((" ".join(m["content"].split()) for m in record["messages"]
                          if m["role"] == "user"), "")
            if title:
                choice = (title[:42] + ("…" if len(title) > 42 else ""), session_id)
                sessions.append((*choice, updated_at) if include_timestamp else choice)
        except (OSError, sqlite3.Error, ValueError, AttributeError, KeyError, TypeError):
            continue
        if limit is not None and len(sessions) >= limit:
            break
    return sessions


def delete_chat(session_id):
    path = _session_path(session_id)
    if path.resolve() != path or not path.is_file():
        raise ValueError("找不到可删除的会话")
    store = CheckpointStore(path)
    with store.lease():
        _load(store, session_id)
        path.unlink()


def allocate_chat():
    """Allocate local identity only; no model client or network work."""
    session_id = uuid4().hex
    store = CheckpointStore(_session_path(session_id))
    with store.lease():
        store.save({"kind": "chat", "session_id": session_id, "messages": []})
    return session_id


def create_chat():
    client=_client()
    session_id=allocate_chat()
    return ChatSession(session_id,CheckpointStore(_session_path(session_id)),client)


def resume_chat(session_id):
    path = _session_path(session_id)
    if not path.is_file():
        raise FileNotFoundError("找不到该聊天会话")
    try:
        store = CheckpointStore(path)
    except sqlite3.Error as exc:
        raise ValueError("无法读取聊天历史：数据库已损坏或不可访问") from exc
    _load(store, session_id)
    return ChatSession(session_id, store, None)
