import tempfile
import unittest
from pathlib import Path
from src.application.uploads import authorize_uploads
from src.application.assistant import _save_task
from unittest.mock import patch
from src.application import runs
from src.orchestration.tasks import load_task_definition, prepare_workspace


class UploadTests(unittest.TestCase):
    def test_snapshot_survives_upload_cleanup_and_source_change(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);source=root/'sales.txt';source.write_text('图书 2',encoding='utf-8')
            with authorize_uploads(root,[source]) as grants:
                self.assertEqual(grants[0].destination,'sales.txt')
                with patch.object(runs,'PROJECT_ROOT',root):
                    config=_save_task({'name':'sales','goal':'汇总文件','inputs':{},'outputs':['report.md'],'validator':'agent'},grants)
                source.write_text('changed')
            definition=load_task_definition(config,root)
            prepare_workspace(definition,root/'run')
            self.assertEqual((root/'run/sales.txt').read_text(),'图书 2')
            self.assertFalse(list((root/'tasks/generated').glob('*.uploads')))

    def test_limits_types_encoding_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for name,data in [('code.py',b'x'),('bad.txt',b'\xff'),('big.md',b'x'*(1024*1024+1))]:
                source=root/name;source.write_bytes(data)
                with self.assertRaises(ValueError):
                    with authorize_uploads(root,[source]):pass
            source=root/'ok.txt';source.write_text('ok')
            for paths in ([source]*9,[source]*2):
                with self.assertRaises(ValueError):
                    with authorize_uploads(root,paths):pass

    def test_removing_file_means_no_grant(self):
        with tempfile.TemporaryDirectory() as directory:
            with authorize_uploads(Path(directory),[]) as grants:
                self.assertEqual(grants,())
