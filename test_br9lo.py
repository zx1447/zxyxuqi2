import unittest
from decimal import Decimal
from bs4 import BeautifulSoup
from br9lo_claim import balance_from_page, decide_claim

def soup(s):return BeautifulSoup(s,'html.parser')
def form(label='Claim +50.00 Credits', action='https://client.br9lo.com/renew/claim', disabled=''):
 return soup(f'<form method="POST" action="{action}"><input name="_token" value="abc"><button {disabled}>{label}</button></form>')
class TestClaimGuards(unittest.TestCase):
 def test_balance(self):
  p=soup('<div class="info-box-content"><span class="info-box-text">Credits</span><span class="info-box-number">60.00</span></div>')
  self.assertEqual(balance_from_page(p),Decimal('60'))
 def test_cooldown_skip(self):self.assertIsNone(decide_claim(soup('<button disabled>Server Active (Unlocks at ≤ 10.00 Credits)</button>'),Decimal('60')))
 def test_ready(self):self.assertEqual(decide_claim(form(),Decimal('10')),'abc')
 def test_above_threshold(self):self.assertIsNone(decide_claim(form(),Decimal('11')))
 def test_unexpected_host_fails(self):
  with self.assertRaises(RuntimeError):decide_claim(form(action='https://attacker.example/renew/claim'),Decimal('10'))
 def test_wrong_amount_fails(self):
  with self.assertRaises(RuntimeError):decide_claim(form(label='Claim +100.00 Credits'),Decimal('10'))
 def test_disabled_form_fails(self):
  with self.assertRaises(RuntimeError):decide_claim(form(disabled='disabled'),Decimal('10'))
 def test_missing_balance_fails(self):
  with self.assertRaises(RuntimeError):balance_from_page(soup('<div></div>'))
 def test_unknown_state_fails(self):
  with self.assertRaises(RuntimeError):decide_claim(soup('<div>unavailable</div>'),Decimal('1'))
if __name__=='__main__':unittest.main()
