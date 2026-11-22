import unittest
import xml.etree.ElementTree as ET
from src.ui.trace_visual import render_trace_visual, render_dependency_graph, _layout, _id

class TraceVisualTests(unittest.TestCase):
    def data(self):
        return {"run_id":"fixture","dependencies":{"research":[],"dev":["research"],"qa":["dev"]},
                "node_states":{"research":{"status":"SUCCEEDED","actor_id":"researcher","attempt":1},
                               "dev":{"status":"SUCCEEDED","actor_id":"coder","attempt":2},
                               "qa":{"status":"RUNNING","actor_id":"verifier","attempt":1}},
                "observations":[{"id":"1","kind":"generation","name":"deepseek request","status":"SUCCEEDED",
                    "started_at":100,"ended_at":101,
                    "data":{"subtask_id":"dev","actor_id":"coder","attempt":2,"input_tokens":50,"output_tokens":20}},
                    {"id":"2","kind":"tool","name":"run_python","status":"WAITING_APPROVAL",
                     "started_at":102,"ended_at":103,"data":{"subtask_id":"qa","actor_id":"verifier","attempt":1}},
                    {"id":"3","kind":"tool","name":"run_python","status":"SUCCEEDED",
                     "started_at":104,"ended_at":105,"data":{"subtask_id":"qa","reused_result":True}}]}
    def test_dag_arrows_are_real_dependencies_and_nodes_link_to_groups(self):
        data=self.data();html=render_trace_visual(data)
        xml=html[html.index("<svg "):html.index("</svg>")+6]
        root=ET.fromstring(xml);ns={"s":"http://www.w3.org/2000/svg"}
        links=root.findall("s:a",ns)
        self.assertEqual(len(links),3)
        self.assertEqual(len(root.findall("s:path",ns)),2)
        self.assertIn('research → dev',html)
        for n in data["dependencies"]:
            self.assertIn('href="#'+_id(n)+'"',html)
            self.assertIn('id="'+_id(n)+'"',html)
        self.assertEqual(_layout(data["dependencies"])[0],{"research":0,"dev":1,"qa":2})
    def test_tokens_status_and_approval_reuse_are_visible(self):
        html=render_trace_visual(self.data())
        for word in ["Tokens in 50 / out 20","Attempt 2","Reused result",
                     "Not executed · approval required","run_python","SUCCEEDED","RUNNING"]:
            self.assertIn(word,html)
        self.assertIn("<details",html)
        self.assertNotIn("<script",html)
    def test_invalid_dependency_cycle_does_not_hang_or_claim_order(self):
        deps={"a":["b"],"b":["a"]}
        html=render_dependency_graph({},deps)
        self.assertIn("cyclic",html)
        self.assertEqual(len(_layout(deps)[0]),2)
    def test_arbitrary_node_names_paths_and_outputs_cannot_inject_html(self):
        node='<img src=x onerror="alert(1)">'
        d={"dependencies":{node:[]},"node_states":{node:{"status":"FAILED","actor_id":"<script>x</script>"}},
           "observations":[{"kind":"tool","name":"<script>bad()</script>","status":"FAILED",
            "started_at":0,"ended_at":1,"data":{"subtask_id":node,"path":"<img>","error":"<script>x</script>"}}]}
        text=render_trace_visual(d)
        self.assertNotIn("<img",text)
        self.assertNotIn("<script>",text)
        self.assertIn("&lt;script&gt;",text)
    def test_empty_legacy_and_task_level_calls(self):
        self.assertIn("No task graph recorded",render_trace_visual({}))
        d=self.data()
        d["observations"][0]["data"].pop("subtask_id")
        text=render_trace_visual(d)
        self.assertIn("Task / planning",text)
        self.assertIn('id="'+_id(None)+'"',text)
    def test_missing_dependency_nodes_are_preserved(self):
        d={"dependencies":{"qa":["unavailable"]}}
        html=render_trace_visual(d)
        self.assertIn("unavailable",html)
        self.assertIn("Unknown",html)
        self.assertIn("No detailed calls recorded",html)
