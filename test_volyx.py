import datetime as dt
import unittest
from volyx import daily_due, usage

class Checks(unittest.TestCase):
    def test_daily_cooldown(self):
        now = dt.datetime(2026, 1, 2, tzinfo=dt.timezone.utc)
        self.assertFalse(daily_due('2026-01-01T00:00:00Z', now))
        self.assertTrue(daily_due('2025-12-31T23:59:29Z', now))
    def test_daily_never(self):
        self.assertTrue(daily_due(None, dt.datetime.now(dt.timezone.utc)))
    def test_bad_date(self):
        with self.assertRaises(ValueError): daily_due('2026-01-01', dt.datetime.now(dt.timezone.utc))
    def test_limits(self):
        self.assertEqual(usage({'economy': {'afk_today_mins': 12, 'afk_daily_limit_mins': 180, 'afk_credits_per_min': 5}}), (12,180,5))
    def test_invalid(self):
        with self.assertRaises(ValueError): usage({'economy': {'afk_today_mins': 181, 'afk_daily_limit_mins': 180, 'afk_credits_per_min': 5}})

if __name__ == '__main__': unittest.main()
