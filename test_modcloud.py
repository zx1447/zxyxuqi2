import unittest
from unittest.mock import patch, MagicMock
import base64, json
from datetime import datetime, timedelta, timezone
import modcloud_keepalive as m

class StatusTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(m.os.environ, {'GITHUB_ACTIONS':'false'})
        env.start(); self.addCleanup(env.stop)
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
        responses=[(200,{'customToken':'x'}),(200,{'idToken':'x'}),(200,{'slotUid':'s','tier':'free','expiresAt':'2099-01-01T00:00:00Z'}),(200,{'status':'idle'}),(200,[{'name':'a'}]),(200,{'success':True}),(200,{'status':'running'})]
        with patch.object(m,'EMAIL','e'),patch.object(m,'PASSWORD','p'),patch.object(m,'req',side_effect=responses):self.assertEqual(m.main(),0)
    def test_renew_failed_still_starts(self):
        responses=[(200,{'customToken':'x'}),(200,{'idToken':'x'}),(200,{'slotUid':'s','tier':'free','expiresAt':'2026-01-01T00:00:00Z'}),(500,{}),(200,{'status':'idle'}),(200,[{'name':'a'}]),(200,{'success':True}),(200,{'status':'running'})]
        with patch.object(m,'EMAIL','e'),patch.object(m,'PASSWORD','p'),patch.object(m,'req',side_effect=responses):self.assertEqual(m.main(),1)
    def test_success_verified_and_running(self):
        responses=[(200,{'customToken':'x'}),(200,{'idToken':'x'}),(200,{'slotUid':'s','tier':'free','expiresAt':'2026-01-01T00:00:00Z'}),(200,{'success':True}),(200,{'expiresAt':'2026-01-02T00:00:00Z'}),(200,{'status':'running'})]
        with patch.object(m,'EMAIL','e'),patch.object(m,'PASSWORD','p'),patch.object(m,'req',side_effect=responses):self.assertEqual(m.main(),0)

class RenewalPlanTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
        env = patch.dict(m.os.environ, {'GITHUB_ACTIONS':'false'})
        env.start(); self.addCleanup(env.stop)
        patcher = patch.object(m, 'log')
        patcher.start(); self.addCleanup(patcher.stop)
    def exp(self, seconds):
        return (self.now + timedelta(seconds=seconds)).isoformat()
    def test_later_wait_due_boundaries(self):
        target = m.TARGET_BEFORE_EXPIRY
        self.assertEqual(m.renewal_plan(self.exp(target), self.now), ('due', 0))
        self.assertEqual(m.renewal_plan(self.exp(target + 30), self.now), ('wait', 30))
        self.assertEqual(m.renewal_plan(self.exp(target + m.MAX_WINDOW_WAIT + 1), self.now), ('later', 0))
        self.assertEqual(m.renewal_plan(self.exp(-10), self.now), ('due', 0))
    def test_missing_expiry_rejected(self):
        with self.assertRaises(ValueError): m.renewal_plan(None, self.now)
    def test_not_free_does_not_renew(self):
        with patch.object(m, 'req') as request:
            self.assertFalse(m.renew_when_due('token','s',{'tier':'paid','expiresAt':self.exp(0)}))
            request.assert_not_called()
    def test_wait_rechecks_before_post(self):
        tier={'tier':'free','slotUid':'s','expiresAt':self.exp(7000)}
        with patch.object(m,'renewal_plan',side_effect=[('wait',10),('later',0)]), patch.object(m,'check_status',return_value=True), patch('modcloud_keepalive.time.sleep'), patch.object(m,'req',return_value=(200,tier)) as request:
            self.assertTrue(m.renew_when_due('token','s',tier))
            self.assertEqual(request.call_count,1)
            self.assertNotIn('POST', request.call_args.args)
    def test_wait_then_free_renew_verified(self):
        before={'tier':'free','slotUid':'s','expiresAt':'2026-12-13T14:00:00Z'}
        after={'tier':'free','slotUid':'s','expiresAt':'2026-12-14T12:05:00Z'}
        with patch.object(m,'renewal_plan',side_effect=[('wait',7),('due',0)]), patch.object(m,'check_status',return_value=True), patch('modcloud_keepalive.time.sleep') as sleep, patch.object(m,'req',side_effect=[(200,before),(200,{'success':True}),(200,after)]) as request:
            self.assertTrue(m.renew_when_due('token','s',before))
            sleep.assert_called_once_with(7)
            self.assertEqual(sum(1 for c in request.call_args_list if len(c.args)>1 and c.args[1]=='POST'),1)
    def test_unexpected_slot_does_not_post(self):
        tier={'tier':'free','slotUid':'s','expiresAt':self.exp(7000)}
        with patch.object(m,'renewal_plan',return_value=('wait',1)), patch.object(m,'check_status',return_value=True), patch('modcloud_keepalive.time.sleep'), patch.object(m,'req',return_value=(200,{'tier':'free','slotUid':'other'})) as request:
            self.assertFalse(m.renew_when_due('token','s',tier))
            self.assertEqual(request.call_count,1)
    def test_early_block_still_checks_status(self):
        responses=[(200,{'customToken':'x'}),(200,{'idToken':'x'}),(200,{'slotUid':'s','tier':'free','expiresAt':'2026-01-01T00:00:00Z'}),(400,{'code':'EARLY_RENEWAL_BLOCKED'}),(200,{'status':'running'})]
        with patch.object(m,'EMAIL','e'),patch.object(m,'PASSWORD','p'),patch.object(m,'req',side_effect=responses): self.assertEqual(m.main(),0)

class DynamicScheduleTests(unittest.TestCase):
    def setUp(self): self.now=datetime(2026,12,13,12,0,tzinfo=timezone.utc)
    def test_target_rounds_up_and_midnight(self):
        self.assertEqual(m.target_cron('2026-12-14T04:02:56Z', self.now), '8 2 * * *')
        self.assertEqual(m.target_cron('2026-12-14T01:00:00Z', self.now), '5 23 * * *')
    def test_past_target_retries_in_30_minutes(self):
        self.assertEqual(m.target_cron('2026-12-13T12:30:00Z',self.now),'30 12 * * *')
    def test_rewrite_preserves_four_hour_fallback(self):
        src="  - cron: '13 */4 * * *'\n  - cron: '2 0 * * *' # MODCLOUD_DYNAMIC_CRON\n"
        out=m.rewrite_dynamic_cron(src,'8 2 * * *')
        self.assertIn("cron: '13 */4 * * *'",out);self.assertIn("cron: '8 2 * * *' # MODCLOUD_DYNAMIC_CRON",out)
    def test_wrong_or_repeated_marker_fails(self):
        with self.assertRaises(ValueError):m.rewrite_dynamic_cron("  - cron: '0 0 * * *'\n",'8 2 * * *')
        with self.assertRaises(ValueError):m.rewrite_dynamic_cron("  - cron: '13 */4 * * *'\n  - cron: '0 0 * * *' # MODCLOUD_DYNAMIC_CRON\n" * 2,'8 2 * * *')
    def test_invalid_cron_fails(self):
        with self.assertRaises(ValueError):m.rewrite_dynamic_cron('anything','0 24 * * *')
    def test_github_schedule_write_only_expected_file(self):
        source="on:\n  schedule:\n    - cron: '13 */4 * * *'\n    - cron: '0 0 * * *' # MODCLOUD_DYNAMIC_CRON\n"
        info={'encoding':'base64','sha':'abc','path':m.GH_WORKFLOW_PATH,'content':base64.b64encode(source.encode()).decode()}
        response=MagicMock();response.__enter__.return_value.read.return_value=json.dumps(info).encode()
        response2=MagicMock();response2.__enter__.return_value.status=200
        with patch.dict(m.os.environ,{'GITHUB_REPOSITORY':m.GH_REPOSITORY,'MODCLOUD_GH_TOKEN':'secret'}),patch.object(m,'target_cron',return_value='8 2 * * *'),patch.object(m.urllib.request,'urlopen',side_effect=[response,response2]) as request,patch.object(m,'log'):
            self.assertTrue(m.update_dynamic_schedule('2026-12-14T04:02:56Z'))
            self.assertEqual(request.call_count,2)
            put=request.call_args_list[1].args[0]
            self.assertEqual(put.get_method(),'PUT')
            self.assertTrue(put.full_url.endswith('/contents/'+m.GH_WORKFLOW_PATH))
            payload=json.loads(put.data);self.assertEqual(payload['sha'],'abc');self.assertEqual(payload['branch'],'main')
            self.assertIn("cron: '8 2 * * *' # MODCLOUD_DYNAMIC_CRON",base64.b64decode(payload['content']).decode())
    def test_mismatch_repository_no_network(self):
        with patch.dict(m.os.environ,{'GITHUB_REPOSITORY':'other/repo','MODCLOUD_GH_TOKEN':'secret'}),patch.object(m.urllib.request,'urlopen') as request,patch.object(m,'log'):
            self.assertFalse(m.update_dynamic_schedule('2026-12-14T04:02:56Z'));request.assert_not_called()

if __name__ == '__main__': unittest.main()
