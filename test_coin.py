import os, unittest
from unittest.mock import Mock, patch
import coin

class TestState(unittest.TestCase):
    def session(self, text, url='https://www.nova-x.store/dashboard'):
        s=Mock();s.get.return_value=Mock(text=text,url=url);return s
    def test_parse(self):
        s=self.session('<span id="user-coin-balance"><b>1,234</b></span><span id="daily-coin-count"> 2/10 </span>')
        self.assertEqual(coin.state(s),(1234,2,10))
    def test_missing(self):
        with self.assertRaises(RuntimeError):coin.state(self.session('<p>missing</p>'))
    def test_redirect(self):
        with self.assertRaises(RuntimeError):coin.state(self.session('', 'https://www.nova-x.store/login'))
    def test_limit_changed(self):
        s=self.session('<span id="user-coin-balance">2</span><span id="daily-coin-count"> 2/11 </span>')
        with self.assertRaises(RuntimeError):coin.state(s)
    def test_daily_limit(self):
        s=self.session('<span id="user-coin-balance">2</span><span id="daily-coin-count"> 10/10 </span>')
        self.assertEqual(coin.state(s),(2,10,10))

if __name__=='__main__':unittest.main()
