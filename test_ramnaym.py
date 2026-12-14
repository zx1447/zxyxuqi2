import unittest
from datetime import datetime,timezone
from unittest.mock import Mock,patch
import ramnaym_renew as r
import proxy_builder as pb
class Tests(unittest.TestCase):
 def test_expiry(self):
  self.assertEqual(r.parse_expiry('2026-12-06T05:36:08Z'),datetime(2026,12,6,5,36,8,tzinfo=timezone.utc))
  for x in ('','2026-12-06','garbage'):
   with self.assertRaises((RuntimeError,ValueError)):r.parse_expiry(x)
 def test_state(self):
  self.assertEqual(r.state_from_text(' Running '),'running')
  self.assertEqual(r.state_from_text('Offline'),'offline')
  self.assertEqual(r.state_from_text('suspended'),'unknown')
 @patch.object(r,'on_manage')
 @patch.object(r,'state',return_value='running')
 def test_running_does_not_start(self,state,on_manage):
  page=Mock();r.ensure_running(page);page.locator.assert_not_called()
 @patch.object(r,'on_manage')
 @patch.object(r,'state',return_value='unknown')
 def test_unknown_does_not_start(self,state,on_manage):
  page=Mock()
  with self.assertRaises(RuntimeError):r.ensure_running(page)
  page.locator.assert_not_called()
 @patch.object(r,'on_manage')
 @patch.object(r,'state',side_effect=['offline','running'])
 def test_offline_one_start(self,state,on_manage):
  page=Mock();form=page.locator.return_value;form.count.return_value=1;r.ensure_running(page);form.locator.return_value.click.assert_called_once()
class NavigationTests(unittest.TestCase):
 def test_waits_for_delayed_main_navigation(self):
  page=Mock();page.url='https://ramnaymcloud.com/manage/2214';page.context.pages=[page]
  def navigate(_):page.url='https://blitz-ly.com/ramnaym-renew?private=hidden'
  page.wait_for_timeout.side_effect=navigate
  self.assertIs(r.wait_for_sponsor_page(page),page);page.wait_for_timeout.assert_called_once()
 def test_accepts_popup_after_delay(self):
  page=Mock();page.url='https://ramnaymcloud.com/manage/2214';popup=Mock();popup.url='about:blank';page.context.pages=[page,popup]
  page.wait_for_timeout.side_effect=lambda _:setattr(popup,'url','https://blitz-ly.com/ramnaym-renew')
  self.assertIs(r.wait_for_sponsor_page(page),popup)
 def test_rejects_wrong_host_and_timeout(self):
  page=Mock();page.url='https://not-blitz-ly.com/ramnaym-renew';page.context.pages=[page]
  with self.assertRaisesRegex(RuntimeError,'did not open'):r.wait_for_sponsor_page(page,timeout=0)
class ProxyChoiceTests(unittest.TestCase):
 def test_index_selects_distinct_node(self):
  nodes=[{'name':'first'},{'name':'second'}]
  self.assertEqual(pb.select_node(nodes,index='1')['name'],'second')
 def test_out_of_range_does_not_fall_back(self):
  with self.assertRaises(ValueError):pb.select_node([{'name':'first'}],index='1')
 def test_regex_and_default_preserved(self):
  nodes=[{'name':'first'},{'name':'second'}]
  self.assertEqual(pb.select_node(nodes,pick='second')['name'],'second')
  self.assertEqual(pb.select_node(nodes)['name'],'first')
if __name__=='__main__':unittest.main()
