import unittest
from datetime import datetime,timedelta,timezone
from sanatan_afk_guard import policy
class Tests(unittest.TestCase):
    def setUp(self):self.now=datetime(2026,12,24,7,tzinfo=timezone.utc)
    def job(self,start,end,status='completed'):
        return {'name':'afk','status':status,'started_at':start.isoformat(),'completed_at':end.isoformat() if end else None}
    def test_no_history(self):self.assertEqual(policy([],self.now),(0,0))
    def test_one_hour_cooldown(self):
        j=self.job(self.now-timedelta(hours=3),self.now-timedelta(minutes=15))
        count,remaining=policy([j],self.now);self.assertEqual(count,1);self.assertEqual(remaining,45*60)
    def test_full_cooldown(self):
        j=self.job(self.now-timedelta(hours=3),self.now-timedelta(hours=1))
        self.assertEqual(policy([j],self.now),(1,0))
    def test_four_rounds(self):
        jobs=[self.job(self.now-timedelta(hours=i+1),self.now-timedelta(minutes=i*5+10)) for i in range(4)]
        self.assertEqual(policy(jobs,self.now)[0],4)
    def test_beijing_day(self):
        now=datetime(2026,12,24,16,10,tzinfo=timezone.utc)
        yesterday=self.job(datetime(2026,12,24,15,59,tzinfo=timezone.utc),now-timedelta(minutes=2))
        self.assertEqual(policy([yesterday],now)[0],0)
    def test_running_never_overlap(self):
        with self.assertRaises(RuntimeError):policy([self.job(self.now-timedelta(minutes=10),None,'in_progress')],self.now)
    def test_no_end_time_never_blind(self):
        with self.assertRaises(RuntimeError):policy([self.job(self.now-timedelta(hours=3),None)],self.now)
if __name__=='__main__':unittest.main()
