import unittest
from futures_lab.profit_feed_buffer import ProfitFeedBuffer

class ProfitFeedTests(unittest.TestCase):
    def ready(self,b):
        b.connection(login=True,market=True,license_valid=True)
    def test_initial_block(self):
        b=ProfitFeedBuffer()
        self.assertFalse(b.publish(("trade",1)))
        with self.assertRaises(RuntimeError):
            b.drain()
    def test_order(self):
        b=ProfitFeedBuffer(2)
        self.ready(b)
        self.assertTrue(b.publish(("trade",1)))
        self.assertTrue(b.publish(("trade",2)))
        self.assertEqual(b.drain(),((0,("trade",1)),(0,("trade",2))))
    def test_overflow(self):
        b=ProfitFeedBuffer(1)
        self.ready(b)
        self.assertTrue(b.publish(("trade",1)))
        self.assertFalse(b.publish(("trade",2)))
        with self.assertRaises(RuntimeError):
            b.drain()
        self.assertEqual(b.reset(),1)
        self.ready(b)
        self.assertTrue(b.publish(("trade",3)))
        self.assertEqual(b.drain(),((1,("trade",3)),))
    def test_disconnect(self):
        b=ProfitFeedBuffer()
        self.ready(b)
        b.publish(("trade",1))
        b.connection(login=True,market=False,license_valid=True)
        self.ready(b)
        self.assertFalse(b.publish(("trade",2)))
        with self.assertRaises(RuntimeError):
            b.drain()
