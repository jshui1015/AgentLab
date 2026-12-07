import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

from src.application import deployments, runs
from src.evaluation.browser_acceptance import check_browser
from src.evaluation.feature_entries import normalize_feature_path, validate_feature_entries


FEATURES = [
    {"name": "Research insights", "path": "insights/weekly",
     "purpose": "Review weekly research findings",
     "visible_text": ["Evidence synthesis"], "implementation_files": ["app.py"]},
    {"name": "Research library", "path": "/library",
     "purpose": "Browse research methods",
     "visible_text": ["Research methods"], "implementation_files": ["app.py"]},
]

FLASK_APP = '''from flask import Flask
app = Flask(__name__)
@app.get("/")
def home():
    return """<nav><a href="/insights/weekly">Weekly insights</a>
    <a href="/library">Research library</a></nav>"""
@app.get("/insights/weekly")
def insights():
    return "<main><h1>Research insights</h1><p>Evidence synthesis</p></main>"
@app.get("/library")
def library():
    return "<main><h1>Research library</h1><p>Research methods</p></main>"
'''

HTTP_APP = '''from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        pages = {
            "/": '<nav><a href="/insights/weekly">Weekly insights</a></nav>',
            "/insights/weekly": '<main><h1>Research insights</h1><p>Evidence synthesis</p></main>',
        }
        content = pages.get(self.path.split("?", 1)[0])
        self.send_response(200 if content is not None else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        if content is not None:
            self.wfile.write(content.encode("utf-8"))
ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
'''

PLAN = {"steps": [{"action": "assert_visible", "selector": "body"}]}


class FeatureEntryContractTests(unittest.TestCase):
    def test_optional_visible_text_normalizes_without_dropping_checks(self):
        for value, expected in [(None,['Page']),([],['Page']),('Summary',['Summary'])]:
            result=validate_feature_entries([{'name':'Page','path':'/page','purpose':'View page','visible_text':value}])
            self.assertEqual(result[0]['visible_text'],expected)
        for value in [[''], {'text':['Summary']}, ['a'*201]]:
            with self.assertRaises(ValueError):
                validate_feature_entries([{'name':'Page','path':'/page','purpose':'View page','visible_text':value}])
        result=validate_feature_entries([{'name':'Page','path':'/page','purpose':'View page',
            'visible_text':{'heading':'Summary','controls':'Apply'}}])
        self.assertEqual(result[0]['visible_text'],['Summary','Apply'])

    def test_task_extraction_rejects_unresolved_ownership_without_mutation(self):
        from src.application.assistant import validate_task
        task={'name':'demo','goal':'Build a web application','inputs':{},'outputs':['app.py'],
              'validator':'agent','feature_entries':[{'name':'Home','path':'/', 'purpose':'Use app',
              'implementation_files':['templates/future.html']}]}
        with self.assertRaisesRegex(ValueError, 'non-output'):
            validate_task(task)
        self.assertEqual(task['outputs'],['app.py'])
        self.assertEqual(task['feature_entries'][0]['implementation_files'],['templates/future.html'])

    def test_only_safe_local_paths_are_accepted(self):
        for value in ("https://example.test/insights", "//example.test/insights",
                      "javascript:alert(1)", "../secrets", "%252e%252e/secret",
                      "/insights?token=1", "/insights#part", r"\evil"):
            with self.subTest(path=value), self.assertRaises(ValueError):
                normalize_feature_path(value)
        self.assertEqual(normalize_feature_path("insights/weekly"), "/insights/weekly")
        self.assertEqual(normalize_feature_path("/"), "/")
        for template in ('/rooms/<int:room_id>', '/rooms/%3Cint%3Aroom_id%3E', '/rooms/{id}'):
            with self.assertRaisesRegex(ValueError, 'concrete'):
                normalize_feature_path(template)

    def test_web_task_requires_and_normalizes_feature_entries(self):
        from src.application.assistant import validate_task
        task = {"name": "research_site", "goal": "Build a web application",
                "inputs": {}, "outputs": ["app.py"], "validator": "agent"}
        with self.assertRaisesRegex(ValueError, "feature_entries"):
            validate_task(task)
        task["feature_entries"] = [dict(FEATURES[0])]
        validate_task(task)
        self.assertEqual(task["feature_entries"][0]["path"], "/insights/weekly")

    def test_implementation_files_must_belong_to_final_outputs(self):
        entry = dict(FEATURES[0], implementation_files=["previous/app.py"])
        with self.assertRaises(ValueError):
            validate_feature_entries([entry], ["app.py"])


@unittest.skipUnless(os.getenv("AGENTLAB_EXTENDED_DOCKER_TESTS") == "1",
                     "Real Chromium offline Docker")
class BrowserFeatureEntryTests(unittest.TestCase):
    def test_multiple_entries_from_home_and_same_named_previous_file(self):
        result = check_browser(
            {"app.py": FLASK_APP, "previous/app.py": "raise RuntimeError('old delivery')"},
            PLAN, kind="flask", entry="app.py", feature_entries=FEATURES)
        self.assertTrue(result["success"], result)
        self.assertEqual([item["path"] for item in result["features"]],
                         ["/insights/weekly", "/library"])
        self.assertTrue(all(item["passed"] for item in result["features"]))

    def test_existing_route_without_homepage_navigation_fails(self):
        app = FLASK_APP.replace('<a href="/insights/weekly">Weekly insights</a>', "")
        result = check_browser(
            {"app.py": app}, PLAN, kind="flask", entry="app.py",
            feature_entries=[FEATURES[0]])
        self.assertFalse(result["success"])
        self.assertIn("no visible, labeled link", result["features"][0]["error"])

    def test_http_200_with_missing_key_content_fails(self):
        app = FLASK_APP.replace("<p>Evidence synthesis</p>", "<p>Other content</p>")
        result = check_browser(
            {"app.py": app}, PLAN, kind="flask", entry="app.py",
            feature_entries=[FEATURES[0]])
        self.assertFalse(result["success"])
        self.assertIn("missing visible key content", result["features"][0]["error"])


@unittest.skipUnless(os.getenv("AGENTLAB_EXTENDED_DOCKER_TESTS") == "1",
                     "Real deployment and browser Docker end-to-end")
class DeployedFeatureEntryTests(unittest.TestCase):
    evidence = {}

    def test_final_package_deployment_uses_actual_link_and_browser_navigation(self):
        with tempfile.TemporaryDirectory(prefix="agentlab-feature-entry-e2e-") as folder:
            root = Path(folder).resolve()
            (root / "app.py").write_text(HTTP_APP, encoding="utf-8")
            run_id = uuid4().hex
            saved = {"metadata": {"task": {
                "name": "research_site", "goal": "Build a web application",
                "output_files": ["app.py"], "feature_entries": [FEATURES[0]],
            }, "python_image": "agentlab-browser-acceptance:1.64.1"}}
            with patch.object(runs, "get_run_workspace", return_value=root), \
                 patch.object(runs, "read_run_checkpoint", return_value=saved), \
                 patch.object(runs, "get_run_status", return_value={"status": "SUCCEEDED"}):
                state = deployments.start(run_id)
            container = state.get("container")
            volume = state.get("volume")

            def cleanup():
                if container:
                    for args in (("stop", container), ("rm", "-f", container)):
                        try:
                            deployments._docker(*args, timeout=10)
                        except (OSError, ValueError):
                            pass
                if volume:
                    try:
                        deployments._docker("volume", "rm", volume, timeout=10)
                    except (OSError, ValueError):
                        pass

            self.addCleanup(cleanup)
            self.assertEqual(state["status"], "RUNNING", state)
            self.assertTrue(state["entry_verification"]["success"], state)
            self.assertTrue(state["entry_verification"]["features"][0]["passed"], state)
            self.assertNotEqual(urlsplit(state["url"]).port, state["port"])
            self.assertEqual(state["entry_verification"]["features"][0]["path"],
                             "/insights/weekly")
            self.assertEqual(state["entry_verification"]["features"][0]["navigation_label"],
                             "Weekly insights")
            self.assertEqual(state["entry_verification"]["features"][0]["visible_heading"],
                             "Research insights")
            self.assertEqual(state["entry_verification"]["features"][0]["visible_text"],
                             ["Evidence synthesis"])
            type(self).evidence = {
                "deployed_url": state["url"],
                "feature": state["entry_verification"]["features"][0],
                "container_port": state["port"],
            }


if __name__ == "__main__":
    unittest.main()
