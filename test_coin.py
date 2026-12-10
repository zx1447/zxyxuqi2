import unittest
from unittest.mock import Mock,patch
import requests
import coin
class Tests(unittest.TestCase):
    def session(self, text, url='https://www.nova-x.store/dashboard'):
        s=Mock();s.get.return_value=Mock(text=text,url=url,status_code=200);return s
    def test_parse(self):
        s=self.session('<span id="user-coin-balance"><b>1,234</b></span><span id="daily-coin-count"> 2/10 </span>')
        self.assertEqual(coin.state(s),(1234,2,10))
    def test_missing(self):
        with self.assertRaises(RuntimeError):coin.state(self.session('<p>missing</p>'))
    def test_redirect(self):
        with self.assertRaises(RuntimeError):coin.state(self.session('', 'https://www.nova-x.store/login'))
    def test_changed_limit(self):
        s=self.session('<span id="user-coin-balance">2</span><span id="daily-coin-count">2/11</span>')
        with self.assertRaises(RuntimeError):coin.state(s)
    @patch('coin.time.sleep')
    @patch('coin.state',return_value=(3,3,10))
    def test_dropped_post_but_claim_succeeded(self,state,sleep):
        s=Mock();s.post.side_effect=requests.ConnectionError('lost')
        self.assertEqual(coin.claim_one(s,(2,2,10)),(3,3,10));self.assertEqual(s.post.call_count,1)
    @patch('coin.time.sleep')
    @patch('coin.state',side_effect=[(2,2,10),(3,3,10)])
    def test_dropped_post_unchanged_then_retry(self,state,sleep):
        s=Mock();ok=Mock(status_code=200);ok.json.return_value={'ok':True};s.post.side_effect=[requests.ConnectionError('lost'),ok]
        self.assertEqual(coin.claim_one(s,(2,2,10)),(3,3,10));self.assertEqual(s.post.call_count,2)
    @patch('coin.time.sleep')
    @patch('coin.state',return_value=(4,3,10))
    def test_concurrent_change_stops(self,state,sleep):
        s=Mock();s.post.side_effect=requests.ConnectionError('lost')
        with self.assertRaises(RuntimeError):coin.claim_one(s,(2,2,10))
        self.assertEqual(s.post.call_count,1)
    @patch('coin.time.sleep')
    @patch('coin.state',return_value=(2,2,10))
    def test_success_without_balance_change_stops(self,state,sleep):
        s=Mock();s.post.return_value=Mock(status_code=200);s.post.return_value.json.return_value={'ok':True}
        with self.assertRaises(RuntimeError):coin.claim_one(s,(2,2,10))
        self.assertEqual(s.post.call_count,1)
    @patch('coin.time.sleep')
    def test_explicit_rejection_stops(self,sleep):
        s=Mock();s.post.return_value=Mock(status_code=200);s.post.return_value.json.return_value={'ok':False}
        with self.assertRaises(RuntimeError):coin.claim_one(s,(2,2,10))
        self.assertEqual(s.post.call_count,1)
if __name__=='__main__':unittest.main()
