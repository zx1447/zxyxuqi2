import datetime as dt
import unittest
from unittest.mock import Mock,patch
import theberry as b

class Tests(unittest.TestCase):
    def setUp(self):
        silence=patch("builtins.print");silence.start();self.addCleanup(silence.stop)
    def test_cadence(self):
        a=b.ANCHOR_DAY
        self.assertTrue(b.due(a,4));self.assertFalse(b.due(a+2,4));self.assertTrue(b.due(a+4,4));self.assertTrue(b.due(a+2,2));self.assertFalse(b.due(a+3,2))
    @patch('theberry.now_utc',return_value=dt.datetime(2026,1,1,tzinfo=dt.timezone.utc))
    @patch('theberry.req')
    @patch('theberry.free')
    def test_daily_skip_cooldown(self,free,req,now):
        free.return_value={'account':{'active':True,'access':{'ok':True},'coins':15,'coins_earned':15,'daily':{'available':True,'coins':3,'ready_at':'2026-01-02T00:00:00+00:00'}}}
        b.daily(Mock());req.assert_not_called()
    @patch('theberry.now_utc',return_value=dt.datetime(2026,1,1,tzinfo=dt.timezone.utc))
    @patch('theberry.req')
    @patch('theberry.free')
    def test_daily_verified(self,free,req,now):
        old={'active':True,'access':{'ok':True},'coins':15,'coins_earned':15,'daily':{'available':True,'coins':3,'ready_at':None}}
        new={'coins':18,'coins_earned':18,'daily':{'ready_at':'2026-01-02T00:00:00+00:00'}}
        free.side_effect=[{'account':old},{'account':new}];s=Mock();b.daily(s);req.assert_called_once_with(s,'POST','/free/coins/daily')
    @patch('theberry.time.sleep')
    @patch('theberry.get_state',side_effect=['offline','starting','running'])
    @patch('theberry.req')
    def test_start_verified(self,req,state,sleep):
        s=Mock();b.ensure_running(s,'server1');req.assert_called_once_with(s,'POST','/servers/server1/power',json={'signal':'start'})
    @patch('theberry.req')
    @patch('theberry.get_state',return_value='running')
    def test_running_never_started(self,state,req):
        b.ensure_running(Mock(),'server1');req.assert_not_called()
    @patch('theberry.req')
    @patch('theberry.get_state',return_value='stopping')
    def test_stopping_never_started(self,state,req):
        with self.assertRaises(RuntimeError):b.ensure_running(Mock(),'server1')
        req.assert_not_called()
    @patch('theberry.time.sleep')
    @patch('theberry.get_state',return_value='starting')
    @patch('theberry.req')
    def test_starting_not_running_is_failure(self,req,state,sleep):
        with self.assertRaises(RuntimeError):b.ensure_running(Mock(),'server1')
        req.assert_not_called()
    def test_suspended_never_started(self):
        s=Mock();r=Mock(status_code=200);r.json.return_value={'attributes':{'current_state':'offline','is_suspended':True}};s.request.return_value=r
        with self.assertRaises(RuntimeError):b.ensure_running(s,'server1')
        self.assertEqual(s.request.call_count,1)
    @patch('theberry.free',side_effect=[{'servers':[]},{'servers':[]}])
    @patch('theberry.req')
    def test_file_visits_exact_read_only(self,req,free):
        req.return_value=Mock(content=b'hello');s=Mock();b.visits(s)
        self.assertEqual([c.args[1] for c in req.call_args_list],['GET','GET'])
        self.assertEqual([c.kwargs['params']['file'] for c in req.call_args_list],['/eula.txt','/package.json'])
if __name__=='__main__':unittest.main()
