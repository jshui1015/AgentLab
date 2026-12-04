import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from src.ui.role_preview import parse_preview, render_roles


class RolePreviewTests(unittest.TestCase):
    def test_preview_escapes_uploaded_prompt(self):
        html = render_roles('<script>team</script>', {'dev': {'prompt':'<img src=x onerror=alert(1)>','role':'coder'}})
        self.assertNotIn('<script>',html)
        self.assertNotIn('<img ',html)
        self.assertIn('&lt;img',html)
        self.assertIn('<details>',html)

    def test_missing_file_rejected(self):
        with self.assertRaises(ValueError):parse_preview(None)

    def test_unsupported_file_rejected(self):
        with self.assertRaises(ValueError):parse_preview('roles.docx')

    def test_json_preview_does_not_create_group(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'roles.json'
            p.write_text(json.dumps({'name':'Team','agents':[
                {'id':i,'title':i,'role':r,'prompt':'Perform assigned duties.'}
                for i,r in [('lead','supervisor'),('dev','coder'),('qa','verifier')]]}),encoding='utf8')
            with patch('src.application.scenarios._create_group') as create:
                name,roles=parse_preview(p)
                self.assertEqual(name,'Team')
                self.assertEqual(len(roles),3)
                create.assert_not_called()

    def test_invalid_roster_not_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'roles.json'
            p.write_text('{}',encoding='utf8')
            with self.assertRaises(ValueError):parse_preview(p)
