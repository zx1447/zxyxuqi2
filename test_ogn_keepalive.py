import unittest
from unittest.mock import patch
import ogn_keepalive as o

NOW=2000000

def snap(seconds=120,used=0,maximum=2):
    return {'clock':{'session_deadline':(NOW+seconds)*1000,'extensions_used':used},
            'plan':{'max_extensions':maximum}}

class PlanTests(unittest.TestCase):
    def test_unknown_never_starts(self):
        for state in [None,'','unknown','suspended','stopping','installing','error','RUNNING']:
            with self.subTest(state=state):self.assertEqual(o.plan(state,snap(20),NOW)[0], 'unknown')
    def test_offline_starts(self):
        for state in ['offline','stopped']:self.assertEqual(o.plan(state,snap(),NOW)[0], 'start')
    def test_starting_waits_even_when_near_deadline(self):
        self.assertEqual(o.plan('starting',snap(1),NOW)[0], 'none')
    def test_running_renewal_window(self):
        self.assertEqual(o.plan('running',snap(50),NOW)[0], 'extend')
        self.assertEqual(o.plan('running',snap(500),NOW)[0], 'ok')
    def test_expired_running_waits(self):
        self.assertEqual(o.plan('running',snap(-10),NOW)[0], 'wait_expire')
    def test_max_extensions_waits(self):
        self.assertEqual(o.plan('running',snap(40,2,2),NOW)[0], 'ok')
    def test_missing_session_still_no_start(self):
        self.assertEqual(o.plan(None,{},NOW)[0], 'unknown')
        self.assertEqual(o.plan('running',{},NOW)[0], 'ok')

class ExecutionTests(unittest.TestCase):
    def run_once(self,state,snapshot,post_status=200,mode='act'):
        calls=[]
        def fake_api(op,path,method='GET',data=None):
            calls.append((path,method,data));return post_status,{}
        with patch.object(o,'login',return_value=object()),patch.object(o,'get_servers',return_value=[{'uuid':'test-server','name':'test'}]),patch.object(o,'get_state',return_value=state),patch.object(o,'get_session',return_value=snapshot),patch.object(o,'api',side_effect=fake_api),patch.object(o,'DWELL_MIN',0),patch.object(o,'MODE',mode),patch.object(o.time,'time',return_value=NOW):
            rc=o.main()
        return rc,calls
    def test_none_does_not_call_power_or_extend(self):
        rc,calls=self.run_once(None,snap(5));self.assertEqual(calls,[]);self.assertEqual(rc,2)
    def test_offline_calls_only_start(self):
        rc,calls=self.run_once('offline',snap());self.assertEqual(calls,[('/api/client/servers/test-server/power','POST',{'action':'start'})]);self.assertEqual(rc,0)
    def test_starting_does_not_extend(self):
        rc,calls=self.run_once('starting',snap(1));self.assertEqual(calls,[]);self.assertEqual(rc,0)
    def test_extend_409_never_starts(self):
        rc,calls=self.run_once('running',snap(10),409);self.assertEqual(calls,[('/api/client/servers/test-server/ogn-session/extend','POST',{})]);self.assertEqual(rc,2)
    def test_probe_offline_no_write(self):
        rc,calls=self.run_once('offline',snap(),mode='probe');self.assertEqual(calls,[]);self.assertEqual(rc,0)

if __name__=='__main__':unittest.main()
