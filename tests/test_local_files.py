import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from src.application import local_files

class LocalDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        self.run="a"*32
        (self.root/"report.md").write_text("Verified report")
        self.key=json.dumps([self.run,"Verified","","","report.md"])
        self.state={"status":"SUCCEEDED"}
        self.saved={"metadata":{"task":{"output_files":["report.md"]}}}
        for p in [patch.object(local_files.runs,"get_run_workspace",return_value=self.root),
                  patch.object(local_files.runs,"get_run_status",side_effect=lambda r:self.state),
                  patch.object(local_files.runs,"read_run_checkpoint",side_effect=lambda r:self.saved),
                  patch.object(local_files.sys,"platform","win32")]:
            p.start();self.addCleanup(p.stop)
        p=patch.object(local_files.subprocess,"Popen");self.launch=p.start();self.addCleanup(p.stop)
    def test_completed_folder_opens_only_explorer(self):
        text=local_files.reveal_delivery(self.run,client_host="127.0.0.1",folder=True)
        command=self.launch.call_args.args[0]
        self.assertEqual(Path(command[0]).name.lower(),"explorer.exe")
        self.assertEqual(command[1],str(self.root))
        self.assertFalse(self.launch.call_args.kwargs["shell"])
        self.assertIn("Opened",text)
    def test_selected_file_is_revealed_not_executed(self):
        text=local_files.reveal_delivery(self.run,self.key,client_host="::1")
        self.assertEqual(self.launch.call_args.args[0][1:],["/select,",str(self.root/"report.md")])
        self.assertIn("report.md",text)
    def test_pending_or_failed_run_cannot_launch(self):
        for state in ["RUNNING","WAITING_APPROVAL","FAILED"]:
            self.state["status"]=state
            with self.assertRaises(ValueError):
                local_files.reveal_delivery(self.run,self.key,client_host="127.0.0.1")
        self.launch.assert_not_called()
    def test_remote_and_missing_client_rejected(self):
        for host in [None,"192.168.1.2","203.0.113.8","example.com"]:
            with self.assertRaises(ValueError):
                local_files.reveal_delivery(self.run,self.key,client_host=host)
        self.launch.assert_not_called()
    def test_input_other_run_and_traversal_rejected(self):
        for value in [[self.run,"Input","","","report.md"],["b"*32,"Verified","","","report.md"],
                      [self.run,"Verified","","","../report.md"],[self.run,"Verified","","","approval.sqlite"]]:
            with self.assertRaises(ValueError):
                local_files.reveal_delivery(self.run,json.dumps(value),client_host="127.0.0.1")
        self.launch.assert_not_called()
    def test_removed_file_and_nonwindows_rejected(self):
        (self.root/"report.md").unlink()
        self.assertEqual(local_files.availability(self.run,self.key),(True,False))
        with self.assertRaises(ValueError):
            local_files.reveal_delivery(self.run,self.key,client_host="127.0.0.1")
        with patch.object(local_files.sys,"platform","linux"):
            self.assertEqual(local_files.availability(self.run,self.key),(False,False))
            with self.assertRaises(ValueError):
                local_files.reveal_delivery(self.run,self.key,client_host="127.0.0.1")
        self.launch.assert_not_called()
    def test_missing_and_incomplete_selections_are_disabled(self):
        self.assertEqual(local_files.availability("",None),(False,False))
        self.assertEqual(local_files.availability(self.run,None),(True,False))
        self.assertEqual(local_files.availability(self.run,self.key),(True,True))
