import unittest
from src.ui.local_network import configure_local_proxy_bypass


class LocalNetworkTests(unittest.TestCase):
    def test_adds_loopback_and_preserves_both_existing_lists(self):
        env = {"NO_PROXY": "internal.example, localhost", "no_proxy": ".company.example,LOCALHOST",
               "HTTP_PROXY": "http://proxy:8080", "HTTPS_PROXY": "http://proxy:8080"}
        result = configure_local_proxy_bypass(env)
        self.assertEqual(set(result.split(",")), {"internal.example", "localhost", ".company.example", "127.0.0.1", "::1"})
        self.assertEqual(env["NO_PROXY"], env["no_proxy"])
        self.assertEqual(env["HTTPS_PROXY"], "http://proxy:8080")
        self.assertEqual(env["HTTP_PROXY"], "http://proxy:8080")
        self.assertEqual(configure_local_proxy_bypass(env), result)

    def test_empty_configuration(self):
        env = {}
        self.assertEqual(configure_local_proxy_bypass(env), "127.0.0.1,localhost,::1")

    def test_existing_wildcard_is_preserved(self):
        env = {"no_proxy": "*"}
        self.assertEqual(configure_local_proxy_bypass(env), "*,127.0.0.1,localhost,::1")

    def test_applied_before_gradio_import_and_build(self):
        from pathlib import Path
        source = Path("src/ui/gradio_app.py").read_text(encoding="utf-8")
        for marker in ('def build_app():', 'if __name__ == "__main__":'):
            section = source[source.index(marker):]
            self.assertLess(section.index('configure_local_proxy_bypass()'), section.index('import gradio as gr'))
