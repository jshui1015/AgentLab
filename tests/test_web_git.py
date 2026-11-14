import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.tools.git import GitTools
from src.tools.web import WebTools


class WebToolsTests(unittest.TestCase):
    def test_search_parses_title_url_and_snippet(self):
        html = b'''<div class="result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fdoc">Example</a><div class="result__snippet">Useful result</div></div>'''
        web = WebTools()
        web._request = lambda _url: ("text/html", html)
        result = web.search("agent", limit=3)
        self.assertTrue(result.success, result.error)
        parsed = json.loads(result.output)
        self.assertEqual(parsed[0]["title"], "Example")
        self.assertEqual(parsed[0]["url"], "https://example.com/doc")
        self.assertEqual(parsed[0]["snippet"], "Useful result")

    def test_local_network_urls_are_rejected(self):
        web = WebTools()
        for url in ("http://localhost/admin", "http://127.0.0.1/", "http://192.168.1.2/"):
            with self.subTest(url=url):
                self.assertFalse(web.fetch_url(url).success)


class GitToolsTests(unittest.TestCase):
    def test_commit_and_push_to_local_remote(self):
        temp = tempfile.TemporaryDirectory(prefix="agentlab-git-")
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        repo = base / "repo"
        remote = base / "remote.git"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "AgentLab Test"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
        (repo / "a.md").write_text("hello", encoding="utf-8")
        tools = GitTools(repo)
        committed = tools.commit("initial", ["a.md"])
        self.assertTrue(committed.success, committed.error)
        subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)
        subprocess.run(["git", "remote", "add", "origin", str(remote)], cwd=repo, check=True)
        branch = subprocess.run(
            ["git", "branch", "--show-current"], cwd=repo,
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        pushed = tools.push("origin", branch)
        self.assertTrue(pushed.success, pushed.error)


if __name__ == "__main__":
    unittest.main()
