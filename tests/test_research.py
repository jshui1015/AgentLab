"""Research routing, provenance and bounded tool use without external services."""
import contextlib
import io
import json
import socket
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from src.application import assistant, chat, research, runs
from src.cli.app import main
from src.orchestration.models import ToolResult
from src.tools.web import WebTools, _SafeRedirect

URL = "https://weather.example.com/shanghai"
SCOPE = {"question": "今天上海天气怎么样？", "location": "上海", "dates": ["2026-11-13"]}
NOW = datetime(2026, 11, 13, 10, tzinfo=timezone(timedelta(hours=8)))


def action(name, **arguments):
    return json.dumps({"name": name, "arguments": arguments}, ensure_ascii=False)


def final(answer="上海2026-11-13晴，20℃。", urls=None):
    return action("final", answer=answer, source_urls=[URL] if urls is None else urls)


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.client, self.web, self.event = Mock(), Mock(), Mock()
        self.web.search.return_value = ToolResult(True, output=json.dumps([
            {"title": "上海天气", "url": URL, "snippet": "上海2026-11-13晴20℃"}]))
        self.web.fetch_url.return_value = ToolResult(True, output="上海2026-11-13晴20℃")
        patcher = patch.object(research, "current_time", return_value=NOW)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.loop = research.ResearchLoop(self.client, "a" * 32, self.root,
                                          web=self.web, on_event=self.event)

    def run_loop(self, steps):
        self.client.complete.side_effect = steps
        return self.loop.run(SCOPE, [{"role": "user", "content": SCOPE["question"]}])

    def test_search_fetch_answer_and_durable_audit(self):
        answer = self.run_loop([action("web_search", query="上海 2026-11-13 天气"),
                                action("fetch_url", url=URL), final()])
        self.assertIn("20℃", answer)
        self.assertIn(f"]({URL})", answer)
        self.assertIn("已抓取页面", answer)
        self.web.search.assert_called_once()
        self.web.fetch_url.assert_called_once()
        record = json.loads(self.loop.path.read_text())
        self.assertEqual(len(record["events"]), 2)
        self.assertEqual(record["sources"][0]["kind"], "fetch_url")
        self.assertEqual(record["answer"], answer)
        self.assertEqual(self.event.call_count, 4)

    def test_budget_counts_failed_calls_and_stops_fourth_call(self):
        self.web.search.return_value = ToolResult(False, error="timeout")
        answer = self.run_loop([action("web_search", query="weather")] * 4 + [final(urls=[])])
        self.assertEqual(self.web.search.call_count, 3)
        self.assertIn("无法确认", answer)
        record = json.loads(self.loop.path.read_text())
        self.assertTrue(all(e["result"]["error"] == "timeout" for e in record["events"]))
        self.assertTrue(any("预算" in e for e in record["model_errors"]))

    def test_unretrieved_link_and_duplicate_fields_are_rejected(self):
        answer = self.run_loop([action("web_search", query="weather"),
            final(urls=["https://invented.example.com"]),
            '{"name":"final","name":"final","arguments":{}}', final()])
        self.assertNotIn("invented.example.com", answer)
        self.assertEqual(len(self.loop.record["model_errors"]), 2)

    def test_discovered_link_is_fetched_before_citation_even_after_search_budget(self):
        candidate = "https://weather.example.com/forecast/today"
        web = WebTools()
        def page(url):
            if url == candidate:
                return "text/plain", b"Shanghai forecast: sunny."
            return "text/html", b'<a href="/forecast/today">Forecast</a>'
        self.loop.web = web
        scope = {"question": "Find the Shanghai forecast", "location": None, "dates": []}
        self.client.complete.side_effect = [
            action("fetch_url", url=URL),
            action("fetch_url", url=URL + "/a"),
            action("fetch_url", url=URL + "/b"),
            final("Sunny in Shanghai.", [candidate]),
            final("Sunny in Shanghai.", [candidate]),
        ]
        with patch.object(web, "_request", side_effect=page) as request:
            answer = self.loop.run(scope, [])
        self.assertEqual(request.call_args_list[-1].args[0], candidate)
        self.assertIn(candidate, answer)
        self.assertEqual(self.loop.sources[candidate]["kind"], "fetch_url")

    def test_scholarly_search_only_cites_papers_with_verified_publication_dates(self):
        url = "https://doi.org/10.1234/current"
        web = WebTools(search_provider="wikipedia")
        self.loop.web = web
        scope = {"question": "Find a recent robot learning paper", "location": None, "dates": [],
                 "domain": "scholarly", "search_query": "robot learning",
                 "date_range": ["2025-11-13", "2026-11-13"]}
        records = [{"DOI": "10.1234/" + key, "title": ["Robot learning"], "type": "journal-article",
                    "published": {"date-parts": [parts]}}
                   for key, parts in [("old", [2024, 11, 1]), ("current", [2026, 1, 5]), ("unknown", [2026])]]
        self.client.complete.side_effect = [
            action("web_search", query="robot"),
            final("A paper about robot learning.", [url]),
        ]
        with patch.object(web, "_request", return_value=("application/json", json.dumps(
                {"message": {"items": records}}).encode())) as request:
            answer = self.loop.run(scope, [])
        self.assertIn("api.crossref.org", request.call_args.args[0])
        self.assertIn("from-pub-date", request.call_args.args[0])
        self.assertIn(url, answer)
        self.assertEqual(list(self.loop.sources), [url])
        self.assertEqual(self.loop.sources[url]["metadata"]["published"], "2026-01-05")

    def test_english_follow_up_accepts_dated_chinese_source_for_same_city(self):
        scope = assistant.parse_intent(json.dumps({
            "kind": "research", "question": "What is today's weather in Shanghai?",
            "location": "Shanghai", "location_aliases": ["上海"], "dates": ["2026-11-13"],
        }))
        self.web.fetch_url.return_value = ToolResult(True, output="上海市\n2026-11-13\n晴20℃")
        self.client.complete.side_effect = [
            action("fetch_url", url=URL), final("Shanghai is sunny, 20°C."),
        ]
        answer = self.loop.run(scope, [{"role": "user", "content": "what about Shanghai"}])
        self.assertIn("Shanghai is sunny", answer)
        self.assertIn("Sources:", answer)
        self.assertFalse(research._location_matches(scope, "Hangzhou 2026-11-13"))
        self.assertTrue(research._location_matches(scope, "SHANGHAI, 2026-11-13"))

    def test_missing_or_wrong_source_date_cannot_claim_weather(self):
        self.web.fetch_url.return_value = ToolResult(True, output="上海2026-11-12晴20℃")
        answer = self.run_loop([action("fetch_url", url=URL), final("今天20℃确定无疑")])
        self.assertNotIn("确定无疑", answer)
        self.assertIn("尚未明确覆盖 2026-11-13", answer)
        self.assertIn(URL, answer)

    def test_insufficient_evidence_only_lists_selected_sources(self):
        self.web.fetch_url.return_value = ToolResult(True, output="上海天气：13日，多云；缺少年月")
        self.web.search.return_value = ToolResult(True, output=json.dumps([
            {"title": "无关结果", "url": "https://unrelated.example.com", "snippet": "不相关"}]))
        answer = self.run_loop([action("web_search", query="上海天气"), action("fetch_url", url=URL), final()])
        self.assertIn(URL, answer)
        self.assertNotIn("unrelated.example.com", answer)
        self.assertIn("尚未明确覆盖", answer)

    def test_netflix_search_ssl_and_403_do_not_become_a_link_only_answer(self):
        self.web.search.return_value = ToolResult(True, output=json.dumps([
            {"title": "Netflix", "url": "https://www.netflix.com", "snippet": "Watch TV Shows"}]))
        self.web.fetch_url.side_effect = [ToolResult(False, error="SSL: UNEXPECTED_EOF_WHILE_READING"),
                                         ToolResult(False, error="HTTP Error 403: Forbidden")]
        answer = self.run_loop([action("web_search", query="上海天气"),
            action("fetch_url", url="https://www.hko.gov.hk/current"),
            action("fetch_url", url="https://www.timeanddate.com/weather"), final(urls=[])])
        self.assertNotIn("netflix.com", answer)
        self.assertNotIn("来源：", answer)
        self.assertIn("SSL连接失败", answer)
        self.assertIn("403", answer)
        self.assertIn("没有提供可引用的相关信息", answer)
        self.assertIn("warning", self.loop.record["events"][0])

    def test_partial_evidence_keeps_verified_quote_without_claiming_today(self):
        self.web.fetch_url.return_value = ToolResult(True, output="上海天气预报 13日（明天）小雨，20℃，年份和月份未标注")
        response = action("final", answer="今天确定20℃", source_urls=[URL], evidence_quotes=[
            {"source_url": URL, "quote": "13日（明天）小雨，20℃"}])
        answer = self.run_loop([action("fetch_url", url=URL), response])
        self.assertIn("13日（明天）小雨，20℃", answer)
        self.assertIn("尚未确认对应所问日期", answer)
        self.assertNotIn("今天确定20℃", answer)
        self.assertIn(URL, answer)

    def test_invented_quote_is_rejected_before_partial_answer(self):
        self.web.fetch_url.return_value = ToolResult(True, output="上海天气预报：13日 小雨")
        response = action("final", answer="实时20℃", source_urls=[URL], evidence_quotes=[
            {"source_url": URL, "quote": "实时20℃"}])
        answer = self.run_loop([action("fetch_url", url=URL), response, final()])
        self.assertNotIn("实时20℃", answer)
        self.assertIn("不能编造", self.loop.record["model_errors"][0])

    def test_hong_kong_fallback_answers_with_values_before_references(self):
        scope = {"question": "今天香港天气怎么样", "location": "香港", "dates": ["2026-11-13"]}
        url = "https://www.qweather.com/weather/hong-kong-101320101.html"
        self.web.search.return_value = ToolResult(True, output=json.dumps([
            {"title": "Netflix", "url": "https://www.netflix.com", "snippet": "Movies"}]))
        self.web.fetch_url.side_effect = [ToolResult(False, error="SSL connection failed"),
            ToolResult(True, output="香港 2026-11-13 00:02 多云 23℃ 东风3级 相对湿度77% 今天最高25℃ 最低21℃")]
        self.client.complete.side_effect = [action("web_search", query="香港天气"),
            action("fetch_url", url="https://www.hko.gov.hk/current"), action("fetch_url", url=url),
            action("final", answer="香港目前多云，约23℃，东风3级；今天预报21–25℃。数据更新于00:02。", source_urls=[url])]
        answer = self.loop.run(scope, [])
        self.assertTrue(answer.startswith("香港目前多云"))
        self.assertIn("23℃", answer)
        self.assertIn(url, answer)
        self.assertNotIn("netflix.com", answer)
        self.assertEqual(len(self.loop.record["events"]), 3)

    def test_mixed_weather_and_unrelated_citations_only_show_weather(self):
        unrelated = "https://www.netflix.com/"
        self.web.search.return_value = ToolResult(True, output=json.dumps([
            {"title": "天气", "url": URL, "snippet": "上海2026-11-13晴20℃"},
            {"title": "Netflix", "url": unrelated, "snippet": "Watch TV"}]))
        answer = self.run_loop([action("web_search", query="上海天气"), final(urls=[URL, unrelated])])
        self.assertIn("20℃", answer)
        self.assertIn(URL, answer)
        self.assertNotIn(unrelated, answer)

    def test_irrelevant_inline_link_must_be_removed_before_answer(self):
        unrelated = "https://www.netflix.com/"
        self.web.search.return_value = ToolResult(True, output=json.dumps([
            {"title": "天气", "url": URL, "snippet": "上海2026-11-13晴20℃"},
            {"title": "Netflix", "url": unrelated, "snippet": "Watch TV"}]))
        answer = self.run_loop([action("web_search", query="上海天气"),
            final(answer="上海20℃，链接：" + unrelated, urls=[URL, unrelated]), final()])
        self.assertNotIn(unrelated, answer)
        self.assertIn("20℃", answer)
        self.assertIn("移除无关链接", self.loop.record["model_errors"][0])

    def test_wrong_location_cannot_claim_weather(self):
        self.web.fetch_url.return_value = ToolResult(True, output="北京2026-11-13晴20℃")
        answer = self.run_loop([action("fetch_url", url=URL), final()])
        self.assertIn("指定地点", answer)
        self.assertNotIn("上海2026-11-13晴", answer)

    def test_forbidden_tools_invalid_args_and_immediate_final_do_not_execute(self):
        steps = [final(), action("git_push"), action("web_search", query="x", limit="20"),
                 action("fetch_url", url="http://127.0.0.1"), action("web_search", query="weather"), final()]
        answer = self.run_loop(steps)
        self.web.search.assert_called_once()
        self.web.fetch_url.assert_not_called()
        self.assertIn("20℃", answer)
        self.assertEqual(len(self.loop.record["model_errors"]), 4)

    def test_model_failure_has_finite_steps_and_no_claimed_search(self):
        self.client.complete.return_value = "not JSON"
        answer = self.loop.run(SCOPE, [])
        self.assertEqual(self.client.complete.call_count, research.MAX_MODEL_STEPS)
        self.web.search.assert_not_called()
        self.assertNotIn("已尝试联网", answer)

    def test_network_exception_logged_then_fetch_can_recover(self):
        self.web.search.side_effect = OSError("network offline")
        answer = self.run_loop([action("web_search", query="weather"), action("fetch_url", url=URL), final()])
        self.assertIn("20℃", answer)
        self.assertEqual(self.loop.record["events"][0]["result"]["error"], "network offline")

    def test_research_intent_validation(self):
        self.assertEqual(assistant.parse_intent(json.dumps({"kind": "research", **SCOPE}))["location"], "上海")
        for change in ({"dates": ["2026-02-30"]}, {"location": ""}, {"dates": "today"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                assistant.parse_intent(json.dumps({"kind": "research", **SCOPE, **change}))

    def test_invalid_json_intent_reports_trailing_content_for_retry(self):
        response = '{"kind":"task"} trailing content'
        with self.assertRaisesRegex(ValueError, "Extra data"):
            assistant.parse_intent(response)

    def test_cli_routes_weather_to_real_loop_with_visible_events(self):
        self.client.complete.side_effect = [json.dumps({"kind": "research", **SCOPE}),
            action("web_search", query="上海 2026-11-13 天气"), final()]
        output = io.StringIO()
        with patch.object(chat, "PROJECT_ROOT", self.root), patch.object(runs, "PROJECT_ROOT", self.root), \
             patch.object(chat, "_client", return_value=self.client), \
             patch.object(research, "WebTools", return_value=self.web), \
             patch.object(runs, "start_run") as execute, \
             patch("builtins.input", side_effect=[SCOPE["question"], "/exit"]), contextlib.redirect_stdout(output):
            self.assertEqual(main(["chat"]), 0)
        execute.assert_not_called()
        self.assertIn("web_search", output.getvalue())
        self.assertIn(URL, output.getvalue())
        self.assertEqual(len(list(self.root.rglob("research/*.json"))), 1)

    def test_research_artifact_task_starts_graph_and_declares_evidence(self):
        self.client.complete.return_value = json.dumps({"kind": "task", "needs_research": True,
            "task": {"name": "weather", "goal": "查上海2026-11-13天气并生成文档", "inputs": {},
                     "outputs": ["weather.md"], "validator": "agent"}})
        with patch.object(chat, "PROJECT_ROOT", self.root), patch.object(runs, "PROJECT_ROOT", self.root), \
             patch.object(chat, "_client", return_value=self.client), \
             patch.object(runs, "start_run", return_value={"run_id": "b"*32, "status": "SUCCEEDED", "workspace": "/example"}) as execute, \
             patch.object(research, "ResearchLoop") as loop:
            session = assistant.create_assistant()
            session.reply("查天气并生成weather.md")
        loop.assert_not_called()
        definition = json.loads(execute.call_args.args[0].read_text())
        self.assertEqual(definition["outputs"], ["weather.md", "sources.md"])
        self.assertIn("web_search", definition["goal"])
        self.assertIn("下游Coder读取", definition["goal"])
        self.assertIn("2026-11-13", definition["goal"])

    def test_graph_search_evidence_is_published_to_downstream_writer(self):
        from src.agents.json_agent import JsonAgent
        from src.llm.scripted import ScriptedClient
        from src.config import Settings
        plan = json.dumps({"requirement_ledger": [{
            "id": "R1", "requirement": "Research the requested weather and produce weather.md.",
            "origin": "user_request", "source_quote": "查上海天气并生成weather.md", "critical": True,
            "acceptance_criteria": ["结论有来源"], "material_assumption": False,
        }], "subtasks": [
            {"id": "search", "goal": "查证天气", "capability": "coder", "dependencies": [],
             "inputs": [], "outputs": ["sources.md"], "acceptance_criteria": ["实际查询并保存来源"]},
            {"id": "write", "goal": "读取证据写报告", "capability": "coder", "dependencies": ["search"],
             "inputs": ["sources.md"], "outputs": ["weather.md"], "acceptance_criteria": ["结论有来源"]},
            {"id": "review", "goal": "核查证据", "capability": "verifier", "dependencies": ["search", "write"],
             "inputs": ["sources.md", "weather.md"], "outputs": [], "acceptance_criteria": ["报告与来源一致"]}]})
        evidence = "上海2026-11-13晴20℃，来源：" + URL
        accept = action("accept_task")
        source_agent = JsonAgent(ScriptedClient([action("web_search", query="上海 天气"),
            action("write_file", path="sources.md", content=evidence), action("finish")]))
        writer_agent = JsonAgent(ScriptedClient([action("read_file", path="sources.md"),
            action("write_file", path="weather.md", content=evidence), action("finish")]))
        agents = [JsonAgent(ScriptedClient(responses)) for responses in
                  ([plan], [], [accept, accept], [accept])]
        agents += [source_agent, writer_agent]
        self.client.complete.return_value = json.dumps({"kind": "task", "needs_research": True,
            "task": {"name": "weather", "goal": "查上海2026-11-13天气并写报告", "inputs": {},
                     "outputs": ["weather.md"], "validator": "agent"}})
        def verify(task, client, execution_evidence, **kwargs):
            for output in task.output_files:
                self.assertEqual((task.workspace / output).read_text(), evidence)
            return {"success": True}
        with patch.object(chat, "PROJECT_ROOT", self.root), patch.object(runs, "PROJECT_ROOT", self.root), \
             patch.object(chat, "_client", return_value=self.client), \
             patch.object(runs, "load_settings", return_value=Settings()), \
             patch.object(runs, "create_agent", side_effect=lambda *args: agents.pop(0)), \
             patch.object(runs, "WebTools", return_value=self.web), \
             patch.object(runs, "verify_with_agent", side_effect=verify):
            answer = assistant.create_assistant().reply("查上海天气并生成weather.md")
        self.assertIn("SUCCEEDED", answer)
        self.web.search.assert_called_once()
        outputs = list((self.root / "runs").glob("*/weather.md"))
        self.assertEqual(len(outputs), 1)
        self.assertEqual(outputs[0].read_text(), evidence)
        self.assertIn(evidence, str(writer_agent.history))



class SearchTransportTests(unittest.TestCase):
    def test_local_settings_load_fake_ip_opt_in_without_exporting_secrets(self):
        from src.config import load_settings
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".env").write_text("AGENTLAB_WEB_ALLOW_FAKE_IP=1\n")
            self.assertTrue(load_settings(root, environ={}).web_allow_fake_ip)
            self.assertFalse(load_settings(root, environ={"AGENTLAB_WEB_ALLOW_FAKE_IP": "0"}).web_allow_fake_ip)

    def test_bing_rss_and_empty_result(self):
        web = WebTools()
        payload = b'<rss><channel><item><title>Example</title><link>https://example.com</link><description>Evidence</description></item></channel></rss>'
        with patch.object(web, "_request", return_value=("application/rss+xml", payload)) as request:
            result = web.search("weather")
        self.assertTrue(result.success, result.error)
        self.assertIn("cn.bing.com", request.call_args.args[0])
        self.assertEqual(json.loads(result.output)[0]["snippet"], "Evidence")
        with patch.object(web, "_request", return_value=("text/html", b"captcha")):
            self.assertFalse(web.search("weather").success)

    def test_fake_ip_proxy_requires_opt_in_and_never_allows_literal_ip(self):
        addresses = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("198.18.0.2", 443))]
        with patch("src.tools.web.socket.getaddrinfo", return_value=addresses):
            with patch.dict("os.environ", {"AGENTLAB_WEB_ALLOW_FAKE_IP": "0"}):
                with self.assertRaises(ValueError):
                    WebTools._validate_url("https://public.example", resolve=True)
            with patch.dict("os.environ", {"AGENTLAB_WEB_ALLOW_FAKE_IP": "1"}):
                WebTools._validate_url("https://public.example", resolve=True)
                with self.assertRaises(ValueError):
                    WebTools._validate_url("https://198.18.0.2", resolve=True)

    def test_dns_private_address_and_redirect_rejected_before_connection(self):
        addresses = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80))]
        with patch("src.tools.web.socket.getaddrinfo", return_value=addresses):
            with self.assertRaises(ValueError):
                WebTools._validate_url("https://public.example", resolve=True)
            with self.assertRaises(ValueError):
                _SafeRedirect().redirect_request(None, None, 302, "", {}, "https://public.example")


if __name__ == "__main__":
    unittest.main()


class OfficialNewsDiscoveryTests(unittest.TestCase):
    def test_discovery_ranks_actual_article_links_without_citing_the_index_as_evidence(self):
        base = "https://hkust.edu.hk"
        ai_article = base + "/news/student-ai-research-workshop"
        unrelated_article = base + "/news/campus-sports-day"
        html = f"""
        <a href="/news/listing?page=2">Next page</a>
        <a href="{unrelated_article}">Sports</a>
        <a href="/news/student-ai-research-workshop">AI workshop</a>
        <a href="{ai_article}#top">Duplicate</a>
        <a href="https://example.com/news/ai-research">Off-site</a>
        """
        web = WebTools(search_provider="wikipedia")
        with patch.object(web, "_request", return_value=("text/html", html.encode())) as request:
            result = web.search_hkust_news("site:hkust.edu.hk AI research", limit=5)
        self.assertTrue(result.success)
        request.assert_called_once_with(base + "/news/listing")
        rows = json.loads(result.output)
        self.assertEqual([row["url"] for row in rows], [ai_article, unrelated_article])
        self.assertEqual(rows[0]["discovery_url"], base + "/news/listing")


class GraphWebBudgetTests(unittest.TestCase):
    def test_duplicate_and_over_budget_preserve_write_and_finish(self):
        from types import SimpleNamespace

        from src.hitl.service import ExecutionContext
        from src.orchestration.models import Task
        from src.orchestration.tool_loop import run_tool_loop, web_evidence
        from src.tools.executor import ExecutionOutcome

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            task = Task("Gather evidence", root, output_files=("sources.md",), validator="agent")
            from src.orchestration.models import Action
            actions = [Action("web_search", {"query": query})
                       for query in ("first", " FIRST ", "second", "third", "fourth", "fifth")]
            actions.extend([Action("fetch_url", {"url": "https://example.com/title-only"}),
                            Action("fetch_url", {"url": "https://example.com/story"}),
                            Action("write_file", {"path": "sources.md", "content": "Evidence"}),
                            Action("finish", {})])
            agent = SimpleNamespace(history=[], next_action=Mock(side_effect=actions))

            def execute(context, action, **options):
                if action.name == "write_file":
                    (root / "sources.md").write_text(action.arguments["content"], encoding="utf-8")
                output = "[]"
                if action.name == "fetch_url":
                    output = ("Home\nProducts\nOverview" if action.arguments["url"].endswith("title-only")
                              else "This official report documents the outcome and explains how the measured results were calculated.")
                return ExecutionOutcome(None, "SUCCEEDED", ToolResult(True, output=output))

            executor = SimpleNamespace(execute_action=Mock(side_effect=execute))
            result = run_tool_loop(task, agent, executor, ExecutionContext(task.id, "coder"),
                                   bounded_research=True)
        self.assertEqual(result["status"], "SUCCEEDED")
        statuses = [event["status"] for event in result["events"]]
        self.assertIn("WEB_DUPLICATE", statuses)
        self.assertIn("WEB_BUDGET_EXHAUSTED", statuses)
        self.assertIn("WEB_INSUFFICIENT_CONTENT", statuses)
        self.assertEqual(executor.execute_action.call_count, 7)
        evidence, = web_evidence(result["events"])
        self.assertEqual(evidence["url"], "https://example.com/story")
        self.assertEqual(evidence["excerpt"], "This official report documents the outcome and explains how the measured results were calculated.")
        self.assertIsNotNone(evidence["retrieved_at"])
