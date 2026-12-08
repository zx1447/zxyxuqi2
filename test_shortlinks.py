import datetime as dt
import unittest
from shortlinks import ready, pick_provider
from volyx import UTC

NOW = dt.datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
class Checks(unittest.TestCase):
    def test_recent_claim_skips(self):
        self.assertFalse(ready([{'type':'shortlink','created_at':'2026-01-01 11:31:00'}],NOW))
    def test_older_claim(self):
        self.assertTrue(ready([{'type':'shortlink','created_at':'2026-01-01 11:29:00'}],NOW))
    def test_insufficient_history(self):
        with self.assertRaises(ValueError):
            ready([{'type':'afk','created_at':'2026-01-01 11:59:00'}]*40,NOW)
    def test_provider_available_and_cap(self):
        p={'id':1,'name':'VolyxHost Link Boost','url_template':'','claims_used':1,'max_claims':24}
        self.assertEqual(pick_provider([p]),p)
        p['claims_used']=24
        self.assertIsNone(pick_provider([p]))
    def test_no_bypass_external(self):
        with self.assertRaises(RuntimeError):
            pick_provider([{'id':1,'name':'VolyxHost Link Boost','url_template':'https://example.com','claims_used':1,'max_claims':24}])

if __name__ == '__main__': unittest.main()
