import json,sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import heretic as h

class HereticTest(unittest.TestCase):
    def test_keys_use_stdin_not_command_line(self):
        with patch.object(h.shutil,'which',return_value='/bin/opencode'),patch.object(h,'run',return_value='') as run:
            self.assertTrue(h.handle(dict(action='connect',provider='nano-gpt',key='test-secret'))['saved'])
            args,payload=run.call_args.args
            self.assertEqual(args,['auth','import'])
            self.assertEqual(json.loads(payload)[0]['value']['key'],'test-secret')
    def test_models_cloud_only_newest_and_name_filter(self):
        data=[dict(providerID=p,id=n,name=n,enabled=True,time=dict(released=t),cost=[]) for p,n,t in [('nano-gpt','Heretic',1),('ollama','local',3),('openrouter','modern',2)]]
        with patch.object(h,'api',return_value=data):
            models=h.models();self.assertEqual([m['id'] for m in models],['openrouter/modern','nano-gpt/Heretic']);self.assertTrue(models[1]['uncensored'])
    def test_chat_only_models_cannot_start_coding(self):
        with patch.object(h,"models",return_value=[dict(id="nano-gpt/demo",tools=False)]):
            with self.assertRaisesRegex(ValueError,"cannot call coding tools"):h.model_ref("nano-gpt/demo")
    def test_empty_success_response(self):
        with patch.object(h,"run",return_value=""):
            self.assertIsNone(h.api("POST","/api/example",{}))
    def test_never_modifies_an_unowned_chat(self):
        with patch.object(h.shutil,'which',return_value='opencode'),patch.object(h,'api',return_value=dict(metadata={})) as api:
            with self.assertRaises(ValueError):h.handle(dict(action='stop',chat='ses_other'))
            self.assertEqual(api.call_count,1);self.assertEqual(api.call_args.args[0],'GET')
    def test_send_has_stable_id_and_cloud_guard(self):
        with patch.object(h.shutil,'which',return_value='opencode'),patch.object(h,'owns',return_value=dict(model=dict(providerID='nano-gpt'))),patch.object(h,'api',return_value=dict(id='ok')) as api:
            h.handle(dict(action='send',chat='ses_test',text='Hello',request='stable123'))
            self.assertEqual(api.call_args.args[2]['id'],'msg_hive_stable123')
        with patch.object(h.shutil,'which',return_value='opencode'),patch.object(h,'owns',return_value=dict(model=dict(providerID='ollama'))):
            with self.assertRaises(ValueError):h.handle(dict(action='send',chat='ses_test',text='Hello',request='stable123'))
    def test_permissions_only_explicit_once_or_deny(self):
        with patch.object(h.shutil,'which',return_value='opencode'),patch.object(h,'owns',return_value={}),patch.object(h,'api',return_value=[dict(id='p1')]) as api:
            with self.assertRaises(ValueError):h.handle(dict(action='permission',chat='ses_test',permission='p1',decision='always'))
            self.assertEqual(api.call_count,1)
    def test_own_chats_only(self):
        with patch.object(h,'api',return_value=[dict(id='old',metadata={}),dict(id='new',metadata=dict(hiveHeretic=True))]):
            self.assertEqual([s['id'] for s in h.chats()],['new'])
    def test_missing_engine_is_actionable_without_api_calls(self):
        with patch.object(h.shutil,'which',return_value=None),patch.object(h,'api') as api:
            result=h.handle(dict(action='catalog'))
            self.assertFalse(result['available']);self.assertIn('@opencode/cli',result['setup']['command']);api.assert_not_called()
    def test_old_engine_needs_upgrade(self):
        with patch.object(h.shutil,'which',return_value='/bin/opencode'),patch.object(h,'run',return_value='1.9.2'),patch.object(h,'api') as api:
            self.assertFalse(h.handle(dict(action='catalog'))['available']);api.assert_not_called()
    def test_engine_appears_without_restart(self):
        with patch.object(h.shutil,'which',return_value='/bin/opencode'),patch.object(h,'run',return_value='2.4.3'),patch.object(h,'models',return_value=[]),patch.object(h,'chats',return_value=[]):
            self.assertTrue(h.handle(dict(action='catalog'))['available'])
if __name__=='__main__':unittest.main()

