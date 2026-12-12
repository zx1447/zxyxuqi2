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

# Simulate network loss without contacting the provider or spending account time.
class FakeWSModule:
 class WebSocketException(Exception): pass
 class WebSocketTimeoutException(WebSocketException): pass
 class WebSocketConnectionClosedException(WebSocketException): pass
class FakeClock:
 def __init__(self):self.t=0
 def now(self):return self.t
 def sleep(self,n):self.t+=n
class FakeSocket:
 def __init__(self,clock,events):self.clock=clock;self.events=list(events);self.closed=False
 def settimeout(self,n):pass
 def send(self,x):pass
 def close(self):self.closed=True
 def recv(self):
  import json
  self.clock.t+=2
  if not self.events:raise FakeWSModule.WebSocketTimeoutException()
  item=self.events.pop(0)
  if isinstance(item,Exception):raise item
  return json.dumps(item)
class TestReconnect(unittest.TestCase):
 def test_disconnect_and_recover(self):
  from pingless_afk import run_afk_stream
  c=FakeClock();opened=[]
  def connect():
   events=([{'type':'state'},FakeWSModule.WebSocketConnectionClosedException()] if not opened else [{'type':'state'},{'type':'reward','balance':2}])
   ws=FakeSocket(c,events);opened.append(ws);return ws
  state,reward,cap=run_afk_stream(connect,18,FakeWSModule,c.now,c.sleep)
  self.assertTrue(state);self.assertTrue(reward);self.assertFalse(cap);self.assertEqual(len(opened),2);self.assertTrue(all(w.closed for w in opened))
 def test_provider_kick_stops_without_retry(self):
  from pingless_afk import run_afk_stream
  c=FakeClock();opened=[]
  def connect():
   ws=FakeSocket(c,[{'type':'kicked'}]);opened.append(ws);return ws
  with self.assertRaisesRegex(RuntimeError,'kicked'):run_afk_stream(connect,60,FakeWSModule,c.now,c.sleep)
  self.assertEqual(len(opened),1)
 def test_repeated_disconnects_fail_closed(self):
  from pingless_afk import run_afk_stream
  c=FakeClock();opened=[]
  def connect():
   ws=FakeSocket(c,[FakeWSModule.WebSocketConnectionClosedException()]);opened.append(ws);return ws
  with self.assertRaisesRegex(RuntimeError,'repeatedly'):run_afk_stream(connect,200,FakeWSModule,c.now,c.sleep)
  self.assertEqual(len(opened),6)

if __name__=='__main__':unittest.main()
