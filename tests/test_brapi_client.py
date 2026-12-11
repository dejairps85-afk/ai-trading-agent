import unittest
from unittest.mock import Mock, MagicMock
from email.message import Message
from hashlib import sha256
from futures_lab.brapi_client import fetch_history
from futures_lab.brapi_history import history_url

class ClientTests(unittest.TestCase):
    def transport(self, raw):
        opener=MagicMock()
        response=MagicMock()
        response.status=200
        response.geturl.return_value=history_url("WINM26")
        response.headers=Message()
        response.headers["Content-Type"]="application/json"
        response.read.return_value=raw
        opener.open.return_value.__enter__.return_value=response
        return opener,response
    def test_fetch(self):
        raw=b'{"future":{"symbol":"WINM26","underlyingAsset":"WIN","history":[{"date":1779235200,"open":null,"high":180000,"low":170000,"close":178000,"settlement":179000,"trades":1,"volume":2}]}}'
        opener,response=self.transport(raw)
        result=fetch_history("WINM26",opener=opener)
        self.assertEqual(result["response_sha256"],sha256(raw).hexdigest())
        self.assertFalse(result["training_approved"])
        self.assertEqual(opener.open.call_args.kwargs["timeout"],15)
    def test_reject(self):
        for raw in (b'{"future":1,"future":2}',b'x'*(2*1024*1024+1)):
            opener,_=self.transport(raw)
            with self.assertRaises(ValueError):
                fetch_history("WINM26",opener=opener)
