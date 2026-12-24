import json
import unittest
import io
from contextlib import redirect_stdout
from unittest.mock import patch
import check_playertick as p

class FakeWS:
    def __init__(self, messages): self.messages=iter(messages); self.sent=[]
    def settimeout(self, _): pass
    def recv(self): return next(self.messages)
    def send(self, message): self.sent.append(json.loads(message))
    def close(self): pass

class Tests(unittest.TestCase):
    def test_offline_is_only_start(self): self.assertEqual(p.choose_action('offline'), 'start')
    def test_running_or_transitional_skip(self):
        for state in ['running', 'starting', 'stopping']:
            with self.subTest(state=state): self.assertEqual(p.choose_action(state), 'wait')
    def test_unknown_refused(self):
        for state in ['unknown', '', 'crashed', 'suspended']:
            with self.subTest(state=state), self.assertRaises(RuntimeError): p.choose_action(state)
    def test_stream_skips_console(self):
        ws=FakeWS([json.dumps({'event':'console output','args':['private']}), json.dumps({'event':'stats','args':[{'state':'running'}]})])
        self.assertEqual(p.read_state(ws, 5), 'running')
    def test_socket_host(self):
        sid='e9cbe87d-6066-4240-bab9-bf90ac3b50c6'
        path=f'/servers/{sid}/ws'
        good='wss://node-2.uk-lon.playertick.com:8443'+path
        self.assertEqual(p.validate_socket_url(good,sid),good)
        for x in ['ws://node.playertick.com'+path,'wss://playertick.com.evil.test'+path,'wss://evil.test'+path,'wss://node.playertick.com'+path+'?token=x','wss://user@node.playertick.com'+path,'wss://node.playertick.com:8444'+path,'wss://node.playertick.com/wrong']:
            with self.subTest(url=x), self.assertRaises(ValueError): p.validate_socket_url(x,sid)
    def test_unexpected_body_event_ignored(self):
        ws=FakeWS([json.dumps(['stats']),json.dumps({'event':'stats','args':[{'state':'OFFLINE'}]})])
        self.assertEqual(p.read_state(ws,5),'offline')
    def test_offline_sends_one_start_and_verifies(self):
        sid='e9cbe87d-6066-4240-bab9-bf90ac3b50c6'
        ws=FakeWS([json.dumps({'event':'stats','args':[{'state':'offline'}]}),json.dumps({'event':'stats','args':[{'state':'running'}]})])
        responses=[{'server':{'uuid':sid,'status':'READY','transferring':False}},{'websocket':{'socket':f'wss://node.playertick.com:8443/servers/{sid}/ws','token':'example'}}]
        with patch.dict('os.environ',{'PLAYERTICK_API_KEY':'example','PLAYERTICK_SERVER_ID':sid},clear=True), patch.object(p,'api_get',side_effect=responses), patch.object(p.websocket,'create_connection',return_value=ws), redirect_stdout(io.StringIO()): p.run()
        self.assertEqual(ws.sent,[{'event':'set state','args':['start']}])
    def test_running_never_sends_start(self):
        sid='e9cbe87d-6066-4240-bab9-bf90ac3b50c6'
        ws=FakeWS([json.dumps({'event':'stats','args':[{'state':'running'}]})])
        responses=[{'server':{'uuid':sid,'status':'READY','transferring':False}},{'websocket':{'socket':f'wss://node.playertick.com:8443/servers/{sid}/ws','token':'example'}}]
        with patch.dict('os.environ',{'PLAYERTICK_API_KEY':'example','PLAYERTICK_SERVER_ID':sid},clear=True), patch.object(p,'api_get',side_effect=responses), patch.object(p.websocket,'create_connection',return_value=ws), redirect_stdout(io.StringIO()): p.run()
        self.assertEqual(ws.sent,[])
if __name__=='__main__': unittest.main()
