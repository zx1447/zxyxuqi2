import unittest
from datetime import datetime,timezone
from unittest.mock import Mock,patch
import ramnaym_renew as r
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
if __name__=='__main__':unittest.main()
