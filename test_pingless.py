import unittest
from datetime import datetime,timedelta,timezone
from pingless_afk import compute_guard,DAILY_SECONDS
class TestGuard(unittest.TestCase):
 def setUp(self):self.now=datetime(2026,12,12,12,0,tzinfo=timezone.utc)
 def test_full_round(self):self.assertEqual(compute_guard(self.now,[],350*60)[0],350*60-30)
 def test_cooldown(self):
  e=self.now-timedelta(minutes=59);self.assertEqual(compute_guard(self.now,[(e-timedelta(hours=2),e)],350*60)[0],0)
 def test_daily_limit(self):
  n=self.now.replace(hour=20);e=n-timedelta(hours=1);s=e-timedelta(hours=14);self.assertEqual(compute_guard(n,[(s,e)],350*60)[0],0)
 def test_remaining_budget(self):
  e=self.now-timedelta(hours=1);s=e-timedelta(hours=11);allowed,used,_=compute_guard(self.now,[(s,e)],350*60);self.assertEqual(used,11*3600);self.assertEqual(allowed,3*3600-30)
 def test_midnight(self):
  n=self.now.replace(hour=23,minute=0);self.assertEqual(compute_guard(n,[],350*60)[0],3600-30)
 def test_prior_day_not_charged(self):
  e=self.now.replace(hour=0)-timedelta(hours=1);s=e-timedelta(hours=3);self.assertEqual(compute_guard(self.now,[(s,e)],350*60)[1],0)
 def test_invalid_history(self):
  with self.assertRaises(ValueError):compute_guard(self.now,[(self.now,self.now-timedelta(hours=1))],350*60)
if __name__=='__main__':unittest.main()
