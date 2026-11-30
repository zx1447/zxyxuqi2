import base64
import unittest
from unittest.mock import patch, MagicMock
import blinky_renew as b
import blinky_probe as p

class Tests(unittest.TestCase):
    def test_due_on_first_run(self):
        self.assertTrue(b.is_check_due({}, now=100000, scheduled=True)[0])
    def test_healthy_before_four_days_skip(self):
        self.assertFalse(b.is_check_due({'last_checked':100000,'expiry_lower_bound':100000+10*86400}, now=100100, scheduled=True)[0])
    def test_failure_retries(self):
        self.assertTrue(b.is_check_due({'last_checked':100000,'expiry_lower_bound':100000+10*86400,'requires_retry':True}, now=100100, scheduled=True)[0])
    def test_power_unknown_never_starts(self):
        s=MagicMock()
        with patch.object(b,'state_of',return_value=('?',False)):
            self.assertFalse(b.ensure_running(s));s.post.assert_not_called()
    def test_power_failure_never_starts(self):
        s=MagicMock()
        with patch.object(b,'state_of',side_effect=RuntimeError):
            self.assertFalse(b.ensure_running(s));s.post.assert_not_called()
    def test_running_no_start(self):
        s=MagicMock()
        with patch.object(b,'state_of',return_value=('running',False)):
            self.assertTrue(b.ensure_running(s));s.post.assert_not_called()
    def test_starting_waits_no_start(self):
        s=MagicMock()
        with patch.object(b,'state_of',side_effect=[('starting',False),('running',False)]),patch.object(b.time,'sleep'):
            self.assertTrue(b.ensure_running(s));s.post.assert_not_called()
    def test_offline_starts(self):
        s=MagicMock();s.post.return_value.status_code=200
        with patch.object(b,'state_of',side_effect=[('offline',False),('running',False)]),patch.object(b,'xhdr',return_value={}),patch.object(b.time,'sleep'):
            self.assertTrue(b.ensure_running(s));s.post.assert_called_once()

class SubscriptionTests(unittest.TestCase):
    def test_plain_subscription(self):
        r=MagicMock(status_code=200,text='vless://dummy@invalid.test:443?type=ws')
        with patch.object(p,'SUBSCRIPTION','http://example.invalid/sub'),patch.object(p.requests,'get',return_value=r):
            self.assertTrue(p.resolve_vless().startswith('vless://'))
    def test_base64_subscription(self):
        text=base64.b64encode(b'vless://dummy@invalid.test:443?type=ws').decode()
        with patch.object(p,'SUBSCRIPTION','http://example.invalid/sub'),patch.object(p.requests,'get',return_value=MagicMock(status_code=200,text=text)):
            self.assertTrue(p.resolve_vless().startswith('vless://'))
    def test_unavailable_subscription_does_not_use_stale_node(self):
        with patch.object(p,'SUBSCRIPTION','http://example.invalid/sub'),patch.object(p,'VLESS','vless://old@invalid'),patch.object(p.requests,'get',return_value=MagicMock(status_code=503)):
            self.assertIsNone(p.resolve_vless())

if __name__=='__main__':unittest.main()
