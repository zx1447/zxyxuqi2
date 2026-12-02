import unittest
from unittest.mock import Mock,patch
import gemhost_keepalive as g

def status(s, suspended=False): return {'status':s, 'is_suspended':suspended}
class Tests(unittest.TestCase):
    def test_running_no_action(self):
        c=Mock();c.status.return_value=status('running');g.process(c,'123');c.start.assert_not_called()
    @patch.object(g,'wait_running')
    def test_starting_waits_no_action(self,w):
        c=Mock();c.status.return_value=status('starting');g.process(c,'123');c.start.assert_not_called();w.assert_called_once()
    @patch.object(g,'wait_running')
    def test_offline_start(self,w):
        c=Mock();c.status.return_value=status('offline');c.start.return_value=(200,{});g.process(c,'123');c.start.assert_called_once_with('123');w.assert_called_once()
    def test_suspended_no_start(self):
        c=Mock();c.status.return_value=status('offline',True)
        with self.assertRaises(RuntimeError):g.process(c,'123')
        c.start.assert_not_called()
    def test_unknown_no_start(self):
        c=Mock();c.status.return_value=status('unknown')
        with self.assertRaises(RuntimeError):g.process(c,'123')
        c.start.assert_not_called()
    def test_capacity_reject_no_repeated_start(self):
        c=Mock();c.status.return_value=status('offline');c.start.return_value=(409,{'code':'FREE_CONCURRENT_LIMIT'})
        with self.assertRaises(RuntimeError):g.process(c,'123')
        c.start.assert_called_once_with('123')
    @patch.object(g.time,'sleep',return_value=None)
    def test_starting_then_running(self,_):
        c=Mock();c.status.side_effect=[status('starting'),status('running')];g.wait_running(c,'123');self.assertEqual(c.status.call_count,2)
    def test_server_error_does_not_prevent_others(self):
        c=Mock();c.servers.return_value=[{'id':1},{'id':2}]
        with patch.object(g,'process',side_effect=[RuntimeError('error'),None]) as p:
            with self.assertRaises(RuntimeError):g.run(c)
            self.assertEqual(p.call_count,2)
if __name__=='__main__':unittest.main()
