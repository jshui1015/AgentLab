"""Conversation state and inbox, independent of graph checkpoint leases."""
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

_BULKY_RESULT_KEYS = frozenset({
    "run_events", "events", "invalidated_results", "results", "plan",
    "subtasks", "graph", "negotiation_events", "timing", "memory",
})


def compact_result(result):
    """Strip bulky graph/event payloads from conversation-store records; keep summary + run_id."""
    if not isinstance(result, dict):
        return result
    slim = {}
    for key, value in result.items():
        if key in _BULKY_RESULT_KEYS:
            continue
        if key == "proposal" and isinstance(value, str) and len(value) > 4000:
            slim[key] = value[:4000]
        elif key in {"content", "clarification", "error"} and isinstance(value, str) and len(value) > 2000:
            slim[key] = value[:2000]
        else:
            slim[key] = value
    return slim


class VersionConflict(ValueError):
    pass

class DuplicateMessage(ValueError):
    pass

class ConversationStore:
    def __init__(self, path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        if self.path.is_symlink(): raise ValueError("Conversation database cannot be a symbolic link")
        with self.connection() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS execution_operations(
              operation_key TEXT PRIMARY KEY, status TEXT NOT NULL, result TEXT, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS delivery_versions(run_id TEXT PRIMARY KEY, delivery_id TEXT NOT NULL, current_run_id TEXT NOT NULL, name TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS conversations(id TEXT PRIMARY KEY, version INTEGER NOT NULL, state TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS conversation_inbox(
              conversation_id TEXT NOT NULL, message_id TEXT NOT NULL, text TEXT NOT NULL,
              status TEXT NOT NULL, decision TEXT, result TEXT, created REAL NOT NULL,
              PRIMARY KEY(conversation_id,message_id));
            CREATE TABLE IF NOT EXISTS conversation_events(
              seq INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL,
              message_id TEXT, kind TEXT NOT NULL, payload TEXT NOT NULL, created REAL NOT NULL);
            """)
    @contextmanager
    def connection(self):
        db=sqlite3.connect(self.path,timeout=10)
        db.row_factory=sqlite3.Row
        try:
            with db: yield db
        finally: db.close()
    def load(self, identity):
        with self.connection() as db:
            row=db.execute("SELECT state FROM conversations WHERE id=?",(identity,)).fetchone()
        return json.loads(row[0]) if row else None
    def find_conversation_for_run(self, run_id):
        if not run_id:
            return None
        with self.connection() as db:
            rows = db.execute("SELECT id, state FROM conversations").fetchall()
        for row in rows:
            try:
                state = json.loads(row["state"])
            except ValueError:
                continue
            if state.get("current_run_id") == run_id or state.get("current_delivery_id") == run_id:
                return row["id"]
            for delivery in state.get("deliveries") or ():
                if run_id in (delivery.get("versions") or ()):
                    return row["id"]
        return None
    def save(self, identity, state, expected_version):
        value={**state,'version':expected_version+1}
        with self.connection() as db:
            if expected_version==0:
                try:db.execute("INSERT INTO conversations VALUES(?,?,?)",(identity,1,json.dumps(value,ensure_ascii=False)))
                except sqlite3.IntegrityError as exc:raise VersionConflict("Conversation changed; reload before updating") from exc
            else:
                cur=db.execute("UPDATE conversations SET version=?,state=? WHERE id=? AND version=?",(value['version'],json.dumps(value,ensure_ascii=False),identity,expected_version))
                if cur.rowcount!=1:raise VersionConflict("Conversation changed; reload before updating")
        return value
    def receive(self, identity, message_id, text):
        if not isinstance(text,str) or not text.strip() or len(text)>16000:raise ValueError("Invalid conversation message")
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            duplicate=db.execute("SELECT message_id FROM conversation_inbox WHERE conversation_id=? AND text=? AND message_id!=? AND status IN ('RECEIVED','INTERPRETED','QUEUED') LIMIT 1",(identity,text,message_id)).fetchone()
            if duplicate:raise DuplicateMessage('This request has already been received and is still being processed.')
            db.execute("INSERT OR IGNORE INTO conversation_inbox VALUES(?,?,?,'RECEIVED',NULL,NULL,?)",(identity,message_id,text,time.time()))
            row=db.execute("SELECT * FROM conversation_inbox WHERE conversation_id=? AND message_id=?",(identity,message_id)).fetchone()
            if row['text']!=text:raise ValueError("Message ID cannot be reused for different content")
        return dict(row)
    def transition(self, identity, message_id, expected, status, *, decision=None, result=None):
        allowed={'RECEIVED':{'INTERPRETED','REJECTED'},'INTERPRETED':{'QUEUED','APPLIED','REJECTED'},'QUEUED':{'APPLIED','REJECTED'}}
        if status not in allowed.get(expected,set()):raise ValueError("Invalid inbox transition")
        stored_result = compact_result(result) if result is not None else None
        with self.connection() as db:
            cur=db.execute("UPDATE conversation_inbox SET status=?,decision=COALESCE(?,decision),result=COALESCE(?,result) WHERE conversation_id=? AND message_id=? AND status=?",(status,json.dumps(decision,ensure_ascii=False) if decision is not None else None,json.dumps(stored_result,ensure_ascii=False) if stored_result is not None else None,identity,message_id,expected))
            if cur.rowcount!=1:raise VersionConflict("Message already processed or changed")
            db.execute("INSERT INTO conversation_events(conversation_id,message_id,kind,payload,created) VALUES(?,?,?,?,?)",(identity,message_id,status,json.dumps({'decision':decision,'result':stored_result},ensure_ascii=False),time.time()))
    def messages(self, identity, statuses=None):
        with self.connection() as db:
            rows=db.execute("SELECT * FROM conversation_inbox WHERE conversation_id=? ORDER BY created,rowid",(identity,)).fetchall()
        return [dict(row) for row in rows if statuses is None or row['status'] in statuses]
    def events(self, identity):
        with self.connection() as db:return [dict(r) for r in db.execute("SELECT * FROM conversation_events WHERE conversation_id=? ORDER BY seq",(identity,))]

    def claim(self, identity, message_id):
        """Reserve interpretation once, without holding a lock over an API call."""
        with self.connection() as db:
            cur=db.execute("UPDATE conversation_inbox SET decision=? WHERE conversation_id=? AND message_id=? AND status='RECEIVED' AND decision IS NULL",(json.dumps({'processing':True}),identity,message_id))
            return cur.rowcount==1
    def queued_for_run(self, run_id):
        with self.connection() as db:
            rows=db.execute("SELECT * FROM conversation_inbox WHERE status='QUEUED' ORDER BY created,rowid").fetchall()
        return [dict(r) for r in rows if json.loads(r['decision'] or '{}').get('target_run')==run_id]

    def retryable_changes(self, run_id):
        with self.connection() as db:
            rows=db.execute("SELECT * FROM conversation_inbox WHERE status IN ('QUEUED','APPLIED') ORDER BY created,rowid").fetchall()
        return [dict(r) for r in rows if json.loads(r['decision'] or '{}').get('target_run')==run_id
            and json.loads(r['decision'] or '{}').get('kind')=='change'
            and (r['status']=='QUEUED' or json.loads(r['result'] or '{}').get('status') in {'FAILED','CANCELLED','NEEDS_CLARIFICATION'})]
    def record_change_retry(self,row,result):
        # Keep the original attempt in immutable events; replace only the
        # current outcome using a compare-and-swap, never a blind status edit.
        slim=compact_result(result)
        payload=json.dumps(slim,ensure_ascii=False)
        with self.connection() as db:
            cur=db.execute("UPDATE conversation_inbox SET result=? WHERE conversation_id=? AND message_id=? AND status='APPLIED' AND result=?",
                (payload,row['conversation_id'],row['message_id'],row['result']))
            if cur.rowcount!=1:raise VersionConflict('Change retry outcome changed concurrently')
            db.execute("INSERT INTO conversation_events(conversation_id,message_id,kind,payload,created) VALUES(?,?,?,?,?)",
                (row['conversation_id'],row['message_id'],'CHANGE_RETRY_RESULT',json.dumps({'previous':compact_result(json.loads(row['result'])),'result':slim},ensure_ascii=False),time.time()))

    def compact_database(self):
        """Trim oversized historical result blobs in inbox/events and reclaim SQLite space."""
        trimmed_inbox = 0
        trimmed_events = 0
        with self.connection() as db:
            for row in db.execute("SELECT conversation_id, message_id, result FROM conversation_inbox WHERE result IS NOT NULL").fetchall():
                try:
                    parsed = json.loads(row["result"])
                except ValueError:
                    continue
                slim = compact_result(parsed)
                encoded = json.dumps(slim, ensure_ascii=False)
                if len(encoded) < len(row["result"]):
                    db.execute("UPDATE conversation_inbox SET result=? WHERE conversation_id=? AND message_id=?",
                               (encoded, row["conversation_id"], row["message_id"]))
                    trimmed_inbox += 1
            for row in db.execute("SELECT seq, payload FROM conversation_events WHERE length(payload) > 4096").fetchall():
                try:
                    parsed = json.loads(row["payload"])
                except ValueError:
                    continue
                if isinstance(parsed, dict) and isinstance(parsed.get("result"), dict):
                    slim_payload = {**parsed, "result": compact_result(parsed["result"])}
                    encoded = json.dumps(slim_payload, ensure_ascii=False)
                    if len(encoded) < len(row["payload"]):
                        db.execute("UPDATE conversation_events SET payload=? WHERE seq=?", (encoded, row["seq"]))
                        trimmed_events += 1
        db = sqlite3.connect(self.path, timeout=30)
        try:
            db.execute("VACUUM")
        finally:
            db.close()
        return {"trimmed_inbox": trimmed_inbox, "trimmed_events": trimmed_events}

    def event(self,identity,message_id,kind,payload):
        with self.connection() as db:
            db.execute("INSERT INTO conversation_events(conversation_id,message_id,kind,payload,created) VALUES(?,?,?,?,?)",(identity,message_id,kind,json.dumps(payload,ensure_ascii=False),time.time()))
    def metrics(self,identity):
        rows=self.messages(identity);events=self.events(identity)
        routing=[json.loads(e['payload']) for e in events if e['kind']=='ROUTE_METRICS']
        routing_seconds=sum(e.get('seconds',0) for e in routing)
        clarifications=0
        duplicates=0
        for r in rows:
            dec=json.loads(r['decision'] or '{}') if r.get('decision') else {}
            res=json.loads(r['result'] or '{}') if r.get('result') else {}
            if dec.get('kind')=='clarify' or res.get('status')=='NEEDS_CLARIFICATION':
                clarifications+=1
            if res.get('status')=='DUPLICATE':
                duplicates+=1
        recovery_started=[json.loads(e['payload']) for e in events if e['kind']=='RECOVERY_ATTEMPT_STARTED']
        recovery_succeeded=0
        for item in recovery_started:
            op=self.execution_result(item.get('operation','')) if item.get('operation') else None
            op_res=json.loads(op['result']) if op and isinstance(op.get('result'),str) else ((op or {}).get('result') or {})
            if isinstance(op_res,dict) and op_res.get('status')=='SUCCEEDED':
                recovery_succeeded+=1
        return {'received_messages':len(rows),'queued_changes':sum(r['status']=='QUEUED' for r in rows),
            'rejected_messages':sum(r['status']=='REJECTED' for r in rows),
            'clarification_turns':clarifications,'duplicate_blocks':duplicates,
            'recovery_attempts':len(recovery_started),'recovery_succeeded':recovery_succeeded,
            'routing_model_calls':sum(e.get('model_calls',0) for e in routing),
            'routing_seconds':routing_seconds,
            'avg_routing_seconds':round(routing_seconds/len(routing),4) if routing else 0.0,
            'per_turn_routing':routing,
            'scope':'Observed routing, clarification, duplicate, and recovery metrics. Semantic wrong-target and repeated-question rates require externally labeled conversation cases.'}

    def index_delivery(self,item):
        with self.connection() as db:
            for run_id in item['versions']:
                db.execute('INSERT INTO delivery_versions VALUES(?,?,?,?) ON CONFLICT(run_id) DO UPDATE SET current_run_id=excluded.current_run_id,name=excluded.name',
                    (run_id,item['id'],item['current_run_id'],item['name']))

    def delivery_version(self,run_id):
        with self.connection() as db:
            row=db.execute('SELECT * FROM delivery_versions WHERE run_id=?',(run_id,)).fetchone()
        return dict(row) if row else None

    def claim_execution(self,key):
        with self.connection() as db:
            cur=db.execute("INSERT OR IGNORE INTO execution_operations VALUES(?,'CLAIMED',NULL,?)",(key,time.time()))
            return cur.rowcount==1

    def execution_result(self,key):
        with self.connection() as db:
            row=db.execute('SELECT * FROM execution_operations WHERE operation_key=?',(key,)).fetchone()
        return dict(row) if row else None

    def complete_execution(self,key,result):
        with self.connection() as db:
            db.execute("UPDATE execution_operations SET status='COMPLETED',result=? WHERE operation_key=? AND status='CLAIMED'",(json.dumps(result,ensure_ascii=False),key))
