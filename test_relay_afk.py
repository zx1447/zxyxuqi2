import unittest
from unittest.mock import patch, Mock
import relay_afk as a

class Tests(unittest.TestCase):
    def test_balance(self):
        self.assertEqual(a.parse_coins('abc\nCoins: 42\nPlan: Default'), 42)
        with self.assertRaises(RuntimeError): a.parse_coins('Coins: unavailable')
    def test_callback_origin(self):
        self.assertTrue(a.callback_ok('https://dashboard.relayhosting.xyz/callback?code=x'))
        for s in ['https://evil.example/callback?code=x','http://dashboard.relayhosting.xyz/callback?code=x','https://dashboard.relayhosting.xyz.evil.example/callback?code=x','https://dashboard.relayhosting.xyz/callback']:
            self.assertFalse(a.callback_ok(s))
    @patch('relay_afk.requests.post')
    @patch('relay_afk.requests.get')
    def test_wrong_account_not_authorized(self, get, post):
        get.return_value = Mock(status_code=200, json=lambda: {'username':'someone'})
        with self.assertRaises(RuntimeError): a.oauth_login('unused')
        post.assert_not_called()
    @patch('relay_afk.requests.post')
    @patch('relay_afk.requests.get')
    def test_invalid_redirect_rejected(self, get, post):
        get.return_value = Mock(status_code=200, json=lambda:{'username':'ajkvip'})
        post.return_value = Mock(status_code=200, json=lambda:{'location':'https://evil.example/callback?code=x'})
        with self.assertRaises(RuntimeError):a.oauth_login('unused')
    def test_missing_websocket_fails(self):
        page=Mock(url='https://dashboard.relayhosting.xyz/afk')
        page.locator.return_value.inner_text.return_value='AFK Page Websocket status: Disconnected!'
        with self.assertRaises(RuntimeError):a.require_afk(page)
    def test_security_check_fails(self):
        page=Mock(url='https://dashboard.relayhosting.xyz/afk')
        page.locator.return_value.inner_text.return_value='AFK Page Websocket status: Connected! Verification required'
        with self.assertRaises(RuntimeError):a.require_afk(page)

if __name__ == '__main__':unittest.main()
