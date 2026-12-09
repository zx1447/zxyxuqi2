import unittest
from unittest.mock import patch
import modcloud_keepalive as m

class StatusTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(m, "log")
        patcher.start()
        self.addCleanup(patcher.stop)
    def test_running(self):
        with patch.object(m, 'req', return_value=(200, {'status':'running'})) as req:
            self.assertTrue(m.check_status('token','slot'))
            self.assertEqual(req.call_args.kwargs['slot_uid'], 'slot')
    def test_idle_not_running(self):
        with patch.object(m, 'req', return_value=(200, {'status':'idle'})):
            self.assertFalse(m.check_status('token','slot'))
    def test_purged_not_running(self):
        with patch.object(m, 'req', return_value=(200, {'status':'purged'})):
            self.assertFalse(m.check_status('token','slot'))
    def test_http_error(self):
        with patch.object(m, 'req', return_value=(403, {})):
            self.assertFalse(m.check_status('token','slot'))
    def test_skip_renewal_still_checks(self):
        with patch.object(m,'EMAIL','e'), patch.object(m,'PASSWORD','p'), patch.object(m,'req',side_effect=[(200,{'customToken':'x'}),(200,{'idToken':'x'}),(200,{'slotUid':'s','expiresAt':'2026-01-01T00:00:00Z'}),(400,{'code':'EARLY_RENEWAL_BLOCKED'}),(200,{'status':'idle'})]):
            self.assertEqual(m.main(),1)
    def test_success_verified_and_running(self):
        with patch.object(m,'EMAIL','e'), patch.object(m,'PASSWORD','p'), patch.object(m,'req',side_effect=[(200,{'customToken':'x'}),(200,{'idToken':'x'}),(200,{'slotUid':'s','expiresAt':'2026-01-01T00:00:00Z'}),(200,{'success':True}),(200,{'expiresAt':'2026-01-02T00:00:00Z'}),(200,{'status':'running'})]):
            self.assertEqual(m.main(),0)
    def test_failed_renewal_still_checks(self):
        with patch.object(m,'EMAIL','e'), patch.object(m,'PASSWORD','p'), patch.object(m,'req',side_effect=[(200,{'customToken':'x'}),(200,{'idToken':'x'}),(200,{'slotUid':'s','expiresAt':'2026-01-01T00:00:00Z'}),(500,{}),(200,{'status':'running'})]):
            self.assertEqual(m.main(),1)

if __name__ == '__main__': unittest.main()
