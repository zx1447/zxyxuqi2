import unittest
from unittest.mock import patch
import modcloud_keepalive as m

class StatusTests(unittest.TestCase):
    def setUp(self):
        for name in ('log','time.sleep'):
            patcher = patch.object(m, 'log') if name == 'log' else patch('modcloud_keepalive.time.sleep')
            patcher.start(); self.addCleanup(patcher.stop)
    def test_running_no_start(self):
        with patch.object(m, 'req', return_value=(200, {'status':'running'})) as request:
            self.assertTrue(m.check_status('token','slot'));self.assertEqual(request.call_count, 1)
    def test_idle_start_and_confirm(self):
        with patch.object(m,'req',side_effect=[(200,{'status':'idle','startCommand':'npm start','savedRuntime':'node'}),(200,[{'name':'package.json'}]),(200,{'success':True}),(200,{'status':'running'})]) as request:
            self.assertTrue(m.check_status('token','slot'))
            args=request.call_args_list[2];self.assertTrue(args.args[0].endswith('/start'));self.assertEqual(args.args[2]['command'],'npm start')
    def test_empty_does_not_start(self):
        with patch.object(m,'req',side_effect=[(200,{'status':'idle'}),(200,[])]) as request:
            self.assertFalse(m.check_status('token','slot'));self.assertEqual(request.call_count,2)
    def test_purged_never_start(self):
        with patch.object(m,'req',return_value=(200,{'status':'purged'})) as request:
            self.assertFalse(m.check_status('token','slot'));self.assertEqual(request.call_count,1)
    def test_http_error(self):
        with patch.object(m,'req',return_value=(403,{})):
            self.assertFalse(m.check_status('token','slot'))
    def test_start_rejected(self):
        with patch.object(m,'req',side_effect=[(200,{'status':'idle'}),(200,[{'name':'main.py'}]),(403,{'code':'AD_REQUIRED'})]):
            self.assertFalse(m.check_status('token','slot'))
    def test_starting_no_duplicate(self):
        with patch.object(m,'req',side_effect=[(200,{'status':'starting'}),(200,{'status':'running'})]) as request:
            self.assertTrue(m.check_status('token','slot'));self.assertEqual(request.call_count,2)
    def test_early_renewal_still_starts(self):
        responses=[(200,{'customToken':'x'}),(200,{'idToken':'x'}),(200,{'slotUid':'s','expiresAt':'2026-01-01T00:00:00Z'}),(400,{'code':'EARLY_RENEWAL_BLOCKED'}),(200,{'status':'idle'}),(200,[{'name':'a'}]),(200,{'success':True}),(200,{'status':'running'})]
        with patch.object(m,'EMAIL','e'),patch.object(m,'PASSWORD','p'),patch.object(m,'req',side_effect=responses):self.assertEqual(m.main(),0)
    def test_renew_failed_still_starts(self):
        responses=[(200,{'customToken':'x'}),(200,{'idToken':'x'}),(200,{'slotUid':'s','expiresAt':'2026-01-01T00:00:00Z'}),(500,{}),(200,{'status':'idle'}),(200,[{'name':'a'}]),(200,{'success':True}),(200,{'status':'running'})]
        with patch.object(m,'EMAIL','e'),patch.object(m,'PASSWORD','p'),patch.object(m,'req',side_effect=responses):self.assertEqual(m.main(),1)
    def test_success_verified_and_running(self):
        responses=[(200,{'customToken':'x'}),(200,{'idToken':'x'}),(200,{'slotUid':'s','expiresAt':'2026-01-01T00:00:00Z'}),(200,{'success':True}),(200,{'expiresAt':'2026-01-02T00:00:00Z'}),(200,{'status':'running'})]
        with patch.object(m,'EMAIL','e'),patch.object(m,'PASSWORD','p'),patch.object(m,'req',side_effect=responses):self.assertEqual(m.main(),0)

if __name__ == '__main__': unittest.main()
