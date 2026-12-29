"""Exercise DPAPI with test strings and mocked OpenAI responses only."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import app


class AISettingsTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(app,'AI_KEY',folder/'keys'/'ai.dpapi'))
        self.enterContext(patch.object(app,'DATA',folder))
        with app.closing(app.db()) as con:
            con.execute('CREATE TABLE items(id TEXT PRIMARY KEY,k TEXT,v TEXT)')
        self.enterContext(patch.dict(os.environ,OPENAI_API_KEY='',QA_MODEL='test-model'))
        self.get = self.enterContext(patch.object(app.requests,'get'))
        self.get.return_value.status_code = 200
        self.get.return_value.json.return_value = {'id':'test-model'}

    def test_save_replace_delete(self):
        os.environ['OPENAI_API_KEY']='env-example'
        self.assertEqual(app.ai_key(),'env-example')
        app.api(dict(op='testAI',key='new-example'))
        self.assertFalse(app.AI_KEY.exists())
        result=app.api(dict(op='saveAI',key='new-example'))
        self.assertTrue(result['aiSaved'])
        self.assertNotIn('new-example',app.AI_KEY.read_text())
        self.assertNotIn('new-example',str(app.api(dict(op='state'))))
        app.api(dict(op='testAI'))
        self.assertEqual(self.get.call_args.kwargs['headers']['Authorization'],'Bearer new-example')
        self.assertFalse(self.get.call_args.kwargs['allow_redirects'])
        self.get.return_value.status_code=401
        with self.assertRaisesRegex(ValueError,'không hợp lệ'):
            app.api(dict(op='saveAI',key='invalid'))
        self.assertEqual(app.ai_key(),'new-example')
        self.assertFalse(app.api(dict(op='forgetAI'))['aiSaved'])
        self.assertEqual(app.ai_key(),'env-example')

    def test_connection_failure(self):
        self.get.side_effect=app.requests.ConnectionError('private-data')
        with self.assertRaises(ValueError) as error:
            app.api(dict(op='saveAI',key='private-data'))
        self.assertNotIn('private-data',str(error.exception))
        self.assertFalse(app.AI_KEY.exists())
        self.assertFalse(app.ai_status()['ai'])

    def test_chat_uses_saved_key(self):
        app.api(dict(op='saveAI',key='local-example'))
        with patch.object(app.requests,'post') as post:
            post.return_value.status_code=200
            post.return_value.json.return_value={'choices':[{'message':{'content':'{"steps":[["Bấm","OK",""]]}'}}]}
            self.assertEqual(app.ai({'prompt':'Click OK'})[0][0],'Bấm')
            self.assertEqual(post.call_args.kwargs['headers']['Authorization'],'Bearer local-example')
            self.assertNotIn('local-example',str(post.call_args.kwargs['json']))
