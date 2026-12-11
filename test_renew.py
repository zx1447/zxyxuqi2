import unittest
from renew import valid_invoice, timestamp, SERVICE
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
    def test_time(self):
        self.assertLess(timestamp('2026-12-07T00:00:00Z'),timestamp('2027-01-07T00:00:00Z'))
        self.assertIsNone(timestamp(None))
if __name__=='__main__': unittest.main()
