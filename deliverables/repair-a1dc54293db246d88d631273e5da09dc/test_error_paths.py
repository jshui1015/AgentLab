import tempfile
import threading
import unittest
import urllib.request
import urllib.error
import urllib.parse
import app

class ErrorPaths(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = app.create_server(host="127.0.0.1", port=0, db_path=self.tmp.name + "/independent.db")
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)
        self.tmp.cleanup()
    def post(self, route, **data):
        request = urllib.request.Request("http://127.0.0.1:%d%s" % (self.server.server_port, route),
            data=urllib.parse.urlencode(data).encode())
        try:
            response = urllib.request.urlopen(request, timeout=5)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            return response.status, response.read().decode("utf-8"), response.headers
    def test_cancel_unknown_member_returns_400_with_escaped_message(self):
        status, body, headers = self.post("/cancel", session_id=1, member="<script>alert(1)</script>")
        self.assertEqual(status, 400)
        self.assertIn("&lt;script&gt;", body)
        self.assertNotIn("<script>", body)
        self.assertIn("not registered", body)
        self.assertIn("charset=utf-8", headers["Content-Type"])
    def test_checkin_unknown_member_returns_400(self):
        status, body, _ = self.post("/organizer/checkin", session_id=1, member="unknown")
        self.assertEqual(status, 400)
        self.assertIn("not registered", body)
        self.assertNotIn("{{", body)
    def test_registration_missing_member_returns_400(self):
        status, body, _ = self.post("/register", session_id=1, member="")
        self.assertEqual(status, 400)
        self.assertIn("required", body)
    def test_renderer_escapes_each_special_character(self):
        text = app.render("error.html", message='\"<b>&hello</b>')
        self.assertIn("&quot;&lt;b&gt;&amp;hello&lt;/b&gt;", text)
        self.assertNotIn("{{", text)
    def test_every_literal_render_template_is_delivered(self):
        import ast
        from pathlib import Path
        tree = ast.parse(Path("app.py").read_text(encoding="utf-8"))
        templates = [node.args[0].value for node in ast.walk(tree)
                     if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                     and node.func.id == "render" and node.args
                     and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)]
        self.assertIn("error.html", templates)
        for name in templates:
            self.assertTrue((Path("templates") / name).is_file(), name)
if __name__ == "__main__":
    unittest.main(verbosity=2)
