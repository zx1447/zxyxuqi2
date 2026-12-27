import datetime as dt
import json
import unittest
from lismo_renew import parse_service, validate


def page(obj, label='Free'):
    payload = '11:' + json.dumps(['$', '$X', None, {'service': obj}])
    return '<p>Renewal total ' + label + '</p><script>self.__next_f.push(' + json.dumps([1, payload]) + ')</script>'


def service(**kw):
    data = {'id':'svc', 'status':'Active', 'coinCost':0, 'durationDays':12,
            'expiresAt':'2027-01-08T05:28:19.400Z', 'addonRamMb':0,
            'addonCpuPercent':0, 'addonDiskMb':0}
    data.update(kw); return data


class Tests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_service(page(service()), 'svc')['id'], 'svc')
    def test_wrong_id(self):
        with self.assertRaises(ValueError): parse_service(page(service()), 'other')
    def test_good(self):
        s=service(); self.assertEqual(validate(s,page(s),'svc').tzinfo,dt.timezone.utc)
    def test_not_free(self):
        s=service(coinCost=1)
        with self.assertRaises(ValueError):validate(s,page(s),'svc')
    def test_addons(self):
        s=service(addonRamMb=512)
        with self.assertRaises(ValueError):validate(s,page(s),'svc')
    def test_changed_cycle(self):
        s=service(durationDays=11)
        with self.assertRaises(ValueError):validate(s,page(s),'svc')
    def test_unconfirmed_ui(self):
        s=service()
        with self.assertRaises(ValueError):validate(s,page(s,'20 coins'),'svc')
    def test_unexpected_status(self):
        s=service(status='Deleted')
        with self.assertRaises(ValueError):validate(s,page(s),'svc')

if __name__ == '__main__': unittest.main()
