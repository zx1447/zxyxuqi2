import unittest
from renew_khanclouds import is_zero, verify_zero_preview, dt, next_renewal, PageParser

class Tests(unittest.TestCase):
    def setUp(self):
        self.service = {'product': {'is_taxable': False}}
        self.preview = {'price': 0, 'subtotal': 0, 'setup_fee': 0, 'tax_preview': None, 'billing_cycle': 'monthly'}
    def test_good_preview(self):
        verify_zero_preview(self.preview, self.service)
    def test_fail_nonzero(self):
        for k in ('price', 'subtotal', 'setup_fee'):
            with self.subTest(k=k):
                with self.assertRaises(RuntimeError): verify_zero_preview(dict(self.preview, **{k: 0.01}), self.service)
    def test_fail_unknown_tax(self):
        with self.assertRaises(RuntimeError): verify_zero_preview(self.preview, {'product': {}})
    def test_fail_nonzero_tax(self):
        with self.assertRaises(RuntimeError): verify_zero_preview(dict(self.preview, tax_preview=1), self.service)
    def test_fail_wrong_cycle(self):
        with self.assertRaises(RuntimeError): verify_zero_preview(dict(self.preview, billing_cycle='yearly'), self.service)
    def test_is_zero(self):
        self.assertTrue(is_zero('0.00'))
        for x in (None, True, 'NaN', '-1', 'bad'):
            self.assertFalse(is_zero(x))
    def test_parse_page(self):
        p = PageParser();p.feed('<div data-page="{&quot;component&quot;:&quot;login&quot;}"></div>');self.assertEqual(p.page['component'], 'login')
    def test_date(self):
        self.assertEqual(dt('2027-01-30T04:59:54Z').hour, 4)
    def test_24_day_anchor(self):
        self.assertEqual(next_renewal({'last_renewed':'2026-12-23T01:20:20Z'}), dt('2027-01-16T01:20:20Z'))
    def test_24_day_missing_anchor(self):
        with self.assertRaises(RuntimeError): next_renewal({})
if __name__ == '__main__': unittest.main()
