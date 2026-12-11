import os,time,unittest
from futures_lab.profitdll_local_probe import supervised
def success():
    return {"structurally_valid":True,"records":4,"order_permission":True}
def crash():
    os._exit(7)
def stall():
    time.sleep(30)
def exception():
    raise ValueError("synthetic secret must not be displayed")
class SupervisorTests(unittest.TestCase):
    def test_success_and_permissions(self):
        r=supervised(success,(),timeout=10)
        self.assertTrue(r["structurally_valid"])
        self.assertEqual(r["records"],4)
        self.assertFalse(r["order_permission"])
    def test_crash(self):
        r=supervised(crash,(),timeout=10)
        self.assertEqual(r["failure"],"worker_exit_failure")
    def test_timeout(self):
        r=supervised(stall,(),timeout=.5)
        self.assertEqual(r["failure"],"worker_timeout")
        self.assertFalse(r["live_approved"])
    def test_redacted_error(self):
        r=supervised(exception,(),timeout=10)
        self.assertEqual(r["failure"],"worker_failed")
        self.assertNotIn("secret",str(r))
if __name__=="__main__":unittest.main()
