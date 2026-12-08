import datetime as dt
import unittest
from unittest.mock import patch
from shortlinks import ready, pick_provider, loop, remaining_wait
from volyx import UTC

NOW = dt.datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
class Checks(unittest.TestCase):
    def test_recent_claim_skips(self):
        self.assertFalse(ready([{'type':'shortlink','created_at':'2026-01-01 11:31:00'}],NOW))
    def test_remaining(self):
        self.assertEqual(remaining_wait([{'type':'shortlink','created_at':'2026-01-01 11:30:00'}], NOW), 600)
    def test_older_claim(self):
        self.assertTrue(ready([{'type':'shortlink','created_at':'2026-01-01 11:19:00'}],NOW))
    def test_insufficient_history(self):
        with self.assertRaises(ValueError):
            ready([{'type':'afk','created_at':'2026-01-01 11:59:00'}]*40,NOW)
    def test_provider_available_and_cap(self):
        p={'id':1,'name':'VolyxHost Link Boost','url_template':'','claims_used':1,'max_claims':24}
        self.assertEqual(pick_provider([p]),p)
        p['claims_used']=24
        self.assertIsNone(pick_provider([p]))
    def test_loop_waits_after_claim(self):
        with patch('shortlinks.run', side_effect=[('claimed',0), ('claimed',0)]), patch('shortlinks.time.sleep') as sleep, patch('shortlinks.time.monotonic', return_value=0):
            loop(max_claims=2)
            sleep.assert_called_once_with(2400)
    def test_loop_stops_on_cap(self):
        with patch('shortlinks.run', return_value=('capped',0)), patch('shortlinks.time.sleep') as sleep:
            loop()
            sleep.assert_not_called()
    def test_no_bypass_external(self):
        with self.assertRaises(RuntimeError):
            pick_provider([{'id':1,'name':'VolyxHost Link Boost','url_template':'https://example.com','claims_used':1,'max_claims':24}])

if __name__ == '__main__': unittest.main()
