import copy, math, unittest
import skycastle_afk as s

BASE={'is_enabled': True, 'daily_usage': {'credits_earned_today': '0', 'sessions_today': '0', 'time_seconds_today': '0'}, 'daily_limits': {'max_credits_per_day':'50','max_sessions_per_day':'3','max_time_per_day_seconds':'30000'}}
class TestGuard(unittest.TestCase):
 def info(self,key,val):
  x=copy.deepcopy(BASE); x['daily_usage'][key]=val; return x
 def test_normal(self): self.assertIsNone(s.check_daily_limits(BASE))
 def test_credit(self): self.assertEqual(s.check_daily_limits(self.info('credits_earned_today','50')), 'credits')
 def test_time(self): self.assertEqual(s.check_daily_limits(self.info('time_seconds_today','30000')), 'time')
 def test_session_numeric(self):
  self.assertEqual(s.check_daily_limits(self.info('sessions_today','10')),'sessions')
  self.assertIsNone(s.check_daily_limits(self.info('sessions_today','3'), check_sessions=False))
 def test_bad_data(self):
  for x in [{},None, self.info('credits_earned_today','nan'), self.info('time_seconds_today',None),self.info('sessions_today','-1')]:
   with self.assertRaises(ValueError):s.check_daily_limits(x)
if __name__=='__main__': unittest.main()
