import subprocess
import unittest
from unittest.mock import Mock,patch
from src.sandbox.runner import DockerRunner
from src.sandbox.docker_errors import DockerEnvironmentError
from src.sandbox.dependencies import prepare_image

class DockerDiagnosticTests(unittest.TestCase):
    def failure(self,result=None,error=None):
        with patch("src.sandbox.runner.subprocess.run",return_value=result,side_effect=error):
            with self.assertRaises(DockerEnvironmentError) as caught:
                DockerRunner().execution_config()
        return caught.exception
    def test_daemon_offline_keeps_real_reason_and_startup_advice(self):
        e=self.failure(Mock(returncode=1,stdout="",stderr="failed to connect to npipe dockerDesktopLinuxEngine: file not found"))
        self.assertEqual(e.code,"docker_engine_unavailable")
        self.assertIn("Start Docker Desktop",str(e))
        self.assertIn("dockerDesktopLinuxEngine",str(e))
        self.assertNotIn("invalid immutable image",str(e))
    def test_cli_missing_is_not_image_missing(self):
        e=self.failure(error=FileNotFoundError("docker"))
        self.assertEqual(e.code,"docker_cli_missing")
        self.assertIn("PATH",str(e))
    def test_timeout_and_permission_failures_have_distinct_codes(self):
        self.assertEqual(self.failure(error=subprocess.TimeoutExpired("docker",10)).code,"docker_inspect_timeout")
        self.assertEqual(self.failure(error=PermissionError("denied")).code,"docker_access_denied")
        self.assertEqual(self.failure(Mock(returncode=1,stdout="",stderr="permission denied connecting to daemon")).code,"docker_access_denied")
    def test_missing_image_has_pull_guidance(self):
        e=self.failure(Mock(returncode=1,stdout="",stderr="Error: No such image: python:3.13-slim"))
        self.assertEqual(e.code,"docker_image_missing")
        self.assertIn("docker pull python:3.13-slim",str(e))
    def test_success_requires_full_immutable_id(self):
        for value in ["sha256:bad","unrecognized","sha256:"+"a"*64+"\nsha256:"+"b"*64]:
            self.assertEqual(self.failure(Mock(returncode=0,stdout=value,stderr="")).code,"docker_image_id_invalid")
        with patch("src.sandbox.runner.subprocess.run",return_value=Mock(returncode=0,stdout="sha256:"+"a"*64+"\n",stderr="")):
            config=DockerRunner().execution_config()
        self.assertEqual(config["image"],"sha256:"+"a"*64)
        self.assertEqual(config["network"],"none")
        self.assertTrue(config["root_readonly"])
    def test_docker_error_detail_is_bounded_and_masks_url_credentials(self):
        e=self.failure(Mock(returncode=1,stdout="",stderr="failed to connect https://user:password@example.com/"+"x"*2000))
        self.assertNotIn("user:password",str(e))
        self.assertLessEqual(len(e.detail),1200)
    def test_cached_image_engine_failure_does_not_trigger_build(self):
        error=DockerEnvironmentError("docker_engine_unavailable","offline","start Docker")
        with patch("src.sandbox.dependencies.DockerRunner.execution_config",
                   side_effect=[{"image":"sha256:"+"a"*64},error]),patch("src.sandbox.dependencies.subprocess.run") as run:
            with self.assertRaises(DockerEnvironmentError):
                prepare_image("python:3.13-slim",{"runtime":["flask"],"test":[]})
            run.assert_not_called()
    def test_missing_cached_image_still_uses_trusted_build(self):
        missing=DockerEnvironmentError("docker_image_missing","missing","rebuild")
        with patch("src.sandbox.dependencies.DockerRunner.execution_config",
                   side_effect=[{"image":"sha256:"+"a"*64},missing,{"image":"sha256:"+"b"*64}]),patch(
                       "src.sandbox.dependencies.subprocess.run",return_value=Mock(returncode=0,stdout="",stderr="")) as run:
            image=prepare_image("python:3.13-slim",{"runtime":["flask"],"test":[]})
        self.assertEqual(image,"sha256:"+"b"*64)
        self.assertEqual(run.call_count,2)
        self.assertEqual(run.call_args_list[1].args[0][1],"build")
