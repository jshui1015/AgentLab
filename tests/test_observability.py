import contextvars
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.observability.recorder import graph_run, span, identity, node_execution, _current
from src.observability.store import Store
from src.observability.redaction import content
from src.llm.deepseek import DeepSeekClient, ModelResponseTruncated
from src.ui.trace_panel import trace_view

class ObservabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.workspace = self.root / "runs" / ("a" * 32)
        self.workspace.mkdir(parents=True)
        self.task = SimpleNamespace(id="a"*32, workspace=self.workspace)
        self.settings = SimpleNamespace(api_key="fixture-secret-123",search_api_key="")
        env = patch.dict(os.environ, {"AGENTLAB_OBSERVABILITY_ENABLED":"true",
                         "AGENTLAB_TRACE_CONTENT":"metadata","AGENTLAB_TRACE_EXPORTER":"none"})
        env.start()
        self.addCleanup(env.stop)
    def read(self):
        return Store(self.workspace/"observability.sqlite",create=False).read()
    def run_body(self, body, **kw):
        return graph_run(lambda task,settings,*args,**kwargs:body())(self.task,self.settings,**kw)
    def test_default_metadata_and_configured_secret_redaction(self):
        def work():
            with span("generation","request") as obs:
                obs.body("input","sensitive fixture-secret-123")
                obs.update(error="credential=fixture-secret-123")
            return {"status":"SUCCEEDED"}
        self.run_body(work)
        value=json.dumps(self.read())
        self.assertNotIn("fixture-secret-123",value)
        self.assertNotIn("sensitive",value)
        self.assertNotIn('"text"',value)
    def test_redacted_opt_in_is_bounded(self):
        with patch.dict(os.environ,{"AGENTLAB_TRACE_CONTENT":"redacted"}):
            self.run_body(lambda:self.write_body("fixture-secret-123 "+"x"*20000))
        row=self.read()["observations"][1] if self.read()["observations"][0]["kind"]=="segment" else self.read()["observations"][0]
        text=json.dumps(self.read())
        self.assertNotIn("fixture-secret-123",text)
        self.assertIn("[REDACTED]",text)
        self.assertIn('"truncated": true',text)
    def write_body(self,value):
        with span("tool","write") as obs:obs.body("arguments",value)
        return {"status":"SUCCEEDED"}
    def test_disabled_creates_no_db(self):
        with patch.dict(os.environ,{"AGENTLAB_OBSERVABILITY_ENABLED":"false"}):
            result=self.run_body(lambda:{"status":"SUCCEEDED"})
        self.assertEqual(result["status"],"SUCCEEDED")
        self.assertFalse((self.workspace/"observability.sqlite").exists())
    def test_disk_failure_does_not_repeat_or_fail_body(self):
        calls=[]
        with patch("src.observability.recorder.Store",side_effect=OSError("disk")):
            self.assertEqual(self.run_body(lambda:calls.append(1) or {"status":"SUCCEEDED"})["status"],"SUCCEEDED")
        self.assertEqual(calls,[1])
    def test_put_failure_does_not_change_tool_body(self):
        with patch.object(Store,"put",side_effect=OSError("disk")):
            self.assertEqual(self.run_body(lambda:self.write_body("ok"))["status"],"SUCCEEDED")
    def test_task_exception_rethrown_and_recorded(self):
        def work():raise ValueError("fixture failure")
        with self.assertRaisesRegex(ValueError,"fixture failure"):self.run_body(work)
        self.assertEqual(self.read()["traces"][0]["status"],"FAILED")
        self.assertEqual(self.read()["observations"][0]["status"],"FAILED")
    def test_repeated_terminal_resume_no_extra_segments(self):
        self.run_body(lambda:{"status":"SUCCEEDED"})
        before=self.read()
        self.run_body(lambda:{"status":"SUCCEEDED"},saved={"timing":{"finished_at":"done"}})
        self.assertEqual(self.read(),before)
    def test_resume_same_trace_new_segment_and_no_duplicate_events(self):
        from src.orchestration.run_events import RunClock
        def work():
            clock=RunClock(self.task.id)
            return {"status":"WAITING_APPROVAL"}
        self.run_body(work)
        self.run_body(lambda:{"status":"SUCCEEDED"},saved={"metadata":{},"timing":{}})
        rows=self.read()
        self.assertEqual(len(rows["traces"]),1)
        self.assertEqual(len([o for o in rows["observations"] if o["kind"]=="segment"]),2)
    def test_parallel_actor_and_parent_isolation(self):
        barrier=threading.Barrier(2)
        @node_execution
        def execute(node):
            barrier.wait()
            with span("tool","read_file"):pass
            return {"status":"SUCCEEDED"}
        def work():
            nodes=[SimpleNamespace(id="node"+str(i),assigned_agent_id="agent"+str(i),attempt_count=1,dependencies=[]) for i in range(2)]
            with ThreadPoolExecutor(2) as pool:
                futures=[pool.submit(contextvars.copy_context().run,execute,n) for n in nodes]
                for f in futures:f.result()
            return {"status":"SUCCEEDED"}
        self.run_body(work)
        rows=self.read()["observations"];parents={r["id"]:r for r in rows}
        for row in rows:
            if row["kind"]=="tool":
                parent=parents[row["parent_id"]]
                self.assertEqual(row["data"]["actor_id"],parent["data"]["actor_id"])
                self.assertEqual(row["data"]["subtask_id"],parent["data"]["subtask_id"])
        self.assertEqual(len([r for r in rows if r["kind"]=="tool"]),2)
    def test_model_usage_and_transport_retry_are_separate_requests(self):
        from tests.test_deepseek import response_for
        response=response_for("done")
        response.read.return_value=json.dumps({"usage":{"prompt_tokens":10,"completion_tokens":3,"total_tokens":13},
            "choices":[{"finish_reason":"stop","message":{"content":"done"}}]}).encode()
        client=DeepSeekClient("fixture-secret-123")
        def work():
            with patch.object(client._opener,"open",side_effect=[TimeoutError(),response]):
                self.assertEqual(client.complete_json([{"role":"user","content":"hello"}]),"done")
            return {"status":"SUCCEEDED"}
        self.run_body(work)
        rows=[r for r in self.read()["observations"] if r["kind"]=="generation"]
        self.assertEqual(len(rows),2)
        self.assertEqual([r["status"] for r in rows],["FAILED","SUCCEEDED"])
        self.assertIsNone(rows[0]["data"].get("input_tokens"))
        self.assertEqual(rows[1]["data"]["input_tokens"],10)
    def test_model_length_failure_is_recorded(self):
        from tests.test_deepseek import response_for
        client=DeepSeekClient("fixture-secret-123")
        def work():
            with patch.object(client._opener,"open",return_value=response_for("partial","length")):
                with self.assertRaises(ModelResponseTruncated):client.complete_json([])
            return {"status":"FAILED"}
        self.run_body(work)
        self.assertEqual([r for r in self.read()["observations"] if r["kind"]=="generation"][0]["status"],"FAILED")
    def test_malformed_model_envelope_keeps_provider_error(self):
        from tests.test_deepseek import response_for
        from src.llm.deepseek import ModelAPIError
        client=DeepSeekClient("fixture-secret-123");response=response_for("unused")
        response.read.return_value=b'{"choices":[{"message":null}]}'
        def work():
            with patch.object(client._opener,"open",return_value=response):
                with self.assertRaises(ModelAPIError):client.complete([])
            return {"status":"FAILED"}
        self.run_body(work)
    def test_export_failure_stays_pending_without_credentials(self):
        from src.observability.langfuse_sink import export_pending
        self.run_body(lambda:{"status":"SUCCEEDED"})
        result=export_pending(self.workspace/"observability.sqlite",{"AGENTLAB_TRACE_EXPORTER":"langfuse"})
        self.assertEqual(result["status"],"pending")
        self.assertTrue(all(e["exported_at"] is None for e in self.read()["outbox"]))
        self.assertEqual(self.read()["traces"][0]["status"],"SUCCEEDED")
    def test_unclosed_spans_marked_interrupted_on_resume(self):
        def work():
            ctx=_current.get()
            ctx["store"].put({"id":"f"*16,"trace_id":ctx["trace_id"],"parent_id":None,"kind":"tool",
                "name":"unknown","status":"RUNNING","started_at":1,"ended_at":None,"data":{}})
            return {"status":"WAITING_APPROVAL"}
        self.run_body(work)
        self.run_body(lambda:{"status":"SUCCEEDED"})
        row=next(r for r in self.read()["observations"] if r["id"]=="f"*16)
        self.assertEqual(row["status"],"INTERRUPTED")
        self.assertTrue(row["data"]["duration_unknown"])
    def test_fresh_process_resume_uses_same_trace(self):
        code="""
import sys
from pathlib import Path
from types import SimpleNamespace
from src.observability.recorder import graph_run
task=SimpleNamespace(id='a'*32,workspace=Path(sys.argv[1]))
@graph_run
def run(task,settings):return {'status':'WAITING_APPROVAL'}
run(task,SimpleNamespace())
"""
        subprocess.run([sys.executable,"-B","-c",code,str(self.workspace)],check=True,capture_output=True)
        self.run_body(lambda:{"status":"SUCCEEDED"})
        self.assertEqual(len(self.read()["traces"]),1)
        self.assertEqual(len(self.read()["observations"]),2)
    def test_ui_empty_state(self):
        self.assertEqual(trace_view("")[1],[])

    def test_approval_resume_reuses_execution_but_records_the_lookup(self):
        from src.hitl.service import ExecutionContext, HumanApprovalService
        from src.hitl.store import ApprovalStore
        from src.tools.executor import ToolExecutor
        from src.orchestration.models import Action
        service=HumanApprovalService(ApprovalStore(self.root/"approval.sqlite"))
        executor=ToolExecutor(self.workspace,service)
        context=ExecutionContext(self.task.id,"coder","node",1)
        action=Action("delete_file",{"path":"draft.md"})
        (self.workspace/"draft.md").write_text("temporary fixture")
        pending={}
        def first():
            pending["outcome"]=executor.execute_action(context,action)
            return {"status":pending["outcome"].status}
        self.run_body(first)
        q=pending["outcome"].request_id
        self.assertTrue(q)
        service.decide_approval(self.task.id,q,"approve")
        executions=[]
        def resume():
            executions.append(executor.execute_action(context,action,q))
            executions.append(executor.execute_action(context,action,q))
            return {"status":"SUCCEEDED"}
        self.run_body(resume)
        self.assertEqual(executions[0].execution_id,executions[1].execution_id)
        rows=[o for o in self.read()["observations"] if o["kind"]=="tool"]
        self.assertEqual(len(rows),3)
        self.assertEqual(rows[0]["status"],"WAITING_APPROVAL")
        self.assertFalse(rows[1]["data"]["reused_result"])
        self.assertTrue(rows[2]["data"]["reused_result"])
        self.assertEqual(len(self.read()["traces"]),1)
    def test_env_file_disable_and_environment_override(self):
        (self.root/".env").write_text("AGENTLAB_OBSERVABILITY_ENABLED=false\n",encoding="utf-8")
        with patch.dict(os.environ,{},clear=False):
            os.environ.pop("AGENTLAB_OBSERVABILITY_ENABLED",None)
            self.run_body(lambda:{"status":"SUCCEEDED"})
        self.assertFalse((self.workspace/"observability.sqlite").exists())
        self.run_body(lambda:{"status":"SUCCEEDED"})
        self.assertTrue((self.workspace/"observability.sqlite").exists())

class GraphTraceIntegrationTests(unittest.TestCase):
    def fixture(self):
        from tests.test_application_runs import ApplicationRunTests
        case=ApplicationRunTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        return case
    def test_actual_graph_revision_preserves_dag_and_attempts(self):
        from src.application import runs
        from src.application.traces import get_run_trace
        case=self.fixture()
        with case.runtime(reject_once=True):
            result=runs.start_run(case.task_path)
        self.assertEqual(result["status"],"SUCCEEDED")
        data=get_run_trace(result["run_id"])
        self.assertTrue(data["dependencies"])
        self.assertTrue(any(o["name"]=="revision.started" for o in data["observations"]))
        self.assertTrue(any(o["data"].get("attempt")==2 for o in data["observations"] if o["kind"]=="agent"))
        before={o["id"] for o in data["observations"] if o["kind"] != "event"}
        with case.runtime(resume=True):runs.resume_run(result["run_id"])
        self.assertEqual({o["id"] for o in get_run_trace(result["run_id"])["observations"] if o["kind"] != "event"},before)
        self.assertEqual(trace_view(result["run_id"])[3]["errors"],data["errors"])

class OTLPTests(unittest.TestCase):
    setUp = ObservabilityTests.setUp
    read = ObservabilityTests.read
    run_body = ObservabilityTests.run_body
    # Separate test method uses the actual optional exporter and a loopback HTTP receiver.
    def test_otlp_wire_ids_timestamps_usage_and_retry(self):
        try:
            from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
            import opentelemetry.sdk.trace
        except ImportError:
            self.skipTest("Install requirements-observability.txt to run wire integration")
        from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
        from src.observability.langfuse_sink import export_pending
        received=[]
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                data=self.rfile.read(int(self.headers["Content-Length"]))
                decoded=ExportTraceServiceRequest.FromString(data);received.append((self.path,decoded))
                self.send_response(200);self.send_header("Content-Type","application/x-protobuf");self.end_headers()
            def log_message(self,*args):pass
        def work():
            with span("generation","fixture",model="deepseek-flash",input_tokens=7,output_tokens=2):pass
            return {"status":"SUCCEEDED"}
        self.run_body(work)
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        cfg={"AGENTLAB_TRACE_EXPORTER":"langfuse","LANGFUSE_BASE_URL":f"http://127.0.0.1:{server.server_port}",
             "LANGFUSE_PUBLIC_KEY":"fixture-public","LANGFUSE_SECRET_KEY":"fixture-private"}
        path=self.workspace/"observability.sqlite"
        try:
            bad=export_pending(path,{"AGENTLAB_TRACE_EXPORTER":"langfuse"})
            self.assertEqual(bad["status"],"pending")
            good=export_pending(path,cfg)
            self.assertEqual(good["status"],"sent")
            self.assertEqual(export_pending(path,cfg)["status"],"idle")
        finally:
            server.shutdown();server.server_close();thread.join()
        self.assertEqual(received[0][0],"/api/public/otel/v1/traces")
        spans=[s for r in received[0][1].resource_spans for scope in r.scope_spans for s in scope.spans]
        local=self.read()["observations"]
        self.assertEqual({s.span_id.hex() for s in spans},{s["id"] for s in local})
        generation=next(s for s in spans if s.name=="fixture")
        attrs={x.key:x.value.string_value for x in generation.attributes}
        self.assertEqual(json.loads(attrs["langfuse.observation.usage_details"]),{"input":7,"output":2})
        self.assertGreater(generation.end_time_unix_nano,generation.start_time_unix_nano)
        self.assertTrue(all(e["exported_at"] is not None for e in self.read()["outbox"]))
