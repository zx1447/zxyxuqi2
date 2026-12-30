import unittest
from unittest.mock import patch, Mock
import sanatan_afk_config as c

class ConfigTests(unittest.TestCase):
    def test_enabled(self):
        self.assertTrue(c.require_afk_enabled({'afk':{'enabled':True}}))
    def test_disabled(self):
        with self.assertRaisesRegex(RuntimeError,'disabled by hosting provider'):
            c.require_afk_enabled({'afk':{'enabled':False}})
    def test_missing_or_invalid_fails_closed(self):
        for value in [None,{}, {'afk':None}, {'afk':{'enabled':'true'}}, {'afk':{}}]:
            with self.subTest(value=value), self.assertRaisesRegex(RuntimeError,'unknown'):
                c.require_afk_enabled(value)
    @patch('sanatan_afk_config.requests.get')
    def test_non_200(self,get):
        get.return_value=Mock(status_code=403)
        with self.assertRaisesRegex(RuntimeError,'HTTP 403'):c.check_public_config()
    @patch('sanatan_afk_config.requests.get')
    def test_invalid_json(self,get):
        get.return_value=Mock(status_code=200);get.return_value.json.side_effect=ValueError()
        with self.assertRaisesRegex(RuntimeError,'invalid JSON'):c.check_public_config()
    @patch('sanatan_afk_config.requests.get')
    def test_http_disabled(self,get):
        get.return_value=Mock(status_code=200);get.return_value.json.return_value={'afk':{'enabled':False}}
        with self.assertRaisesRegex(RuntimeError,'disabled by hosting provider'):c.check_public_config()
    @patch('sanatan_afk_config.requests.get')
    def test_http_enabled(self,get):
        get.return_value=Mock(status_code=200);get.return_value.json.return_value={'afk':{'enabled':True}}
        c.check_public_config()

if __name__=='__main__':unittest.main()
