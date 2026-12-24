import unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
import sanatan_renew as r
class Tests(unittest.TestCase):
    def test_target_only(self):
        data={'servers':[{'id':'other'},{'id':'wanted','nextRenewalAt':'2027-01-01T00:00:00Z'}]}
        self.assertEqual(r.target_server(data,'wanted')['id'],'wanted')
        with self.assertRaises(RuntimeError):r.target_server(data,'missing')
    def test_time_window(self):
        now=datetime(2026,1,1,tzinfo=timezone.utc)
        self.assertTrue(r.need_renew({'status':'active','nextRenewalAt':(now+timedelta(hours=26)).isoformat()},now))
        self.assertFalse(r.need_renew({'status':'active','nextRenewalAt':(now+timedelta(hours=27)).isoformat()},now))
    def test_deleted(self):
        with self.assertRaises(RuntimeError):r.need_renew({'status':'deleted'},datetime.now(timezone.utc))
    def test_naive_timezone_is_not_expected(self):
        self.assertEqual(r.parse_time('2027-01-01T00:00:00Z').utcoffset(),timedelta(0))
if __name__=='__main__':unittest.main()
