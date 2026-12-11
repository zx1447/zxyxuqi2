import unittest
from datetime import date
from renew import valid_invoice, timestamp, SERVICE, renewal_due, power_due
class Checks(unittest.TestCase):
    def setUp(self): self.i={'id':'abc123','serviceId':SERVICE,'status':'PENDING','amount':0}
    def test_valid(self): self.assertTrue(valid_invoice(self.i,'abc123'))
    def test_cost(self):
        for n in (0.01, -1, True, None, '0'):
            self.i['amount']=n; self.assertFalse(valid_invoice(self.i,'abc123'))
    def test_foreign_service(self):
        self.i['serviceId']='other'; self.assertFalse(valid_invoice(self.i,'abc123'))
    def test_wrong_status_or_id(self):
        self.i['status']='PAID'; self.assertFalse(valid_invoice(self.i,'abc123'))
        self.i['status']='PENDING'; self.assertFalse(valid_invoice(self.i,'different'))
    def test_window(self):
        expiry='2027-01-07T06:29:57.198Z'
        exp=timestamp(expiry)
        self.assertFalse(renewal_due(expiry,exp-4*86400-1))
        self.assertTrue(renewal_due(expiry,exp-4*86400))
        self.assertTrue(renewal_due(expiry,exp+1))
        self.assertFalse(renewal_due(None,exp))
    def test_every_five_days(self):
        self.assertTrue(power_due(date(2026,12,11)))
        self.assertFalse(power_due(date(2026,12,15)))
        self.assertTrue(power_due(date(2026,12,16)))
        self.assertTrue(power_due(date(2027,1,5)))
    def test_time(self):
        self.assertLess(timestamp('2026-12-07T00:00:00Z'),timestamp('2027-01-07T00:00:00Z'))
        self.assertIsNone(timestamp(None))
if __name__=='__main__': unittest.main()
