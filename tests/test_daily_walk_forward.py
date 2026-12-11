import unittest
from datetime import date, timedelta
from scripts.daily_walk_forward import samples, evaluate

class DailyWalkForwardTest(unittest.TestCase):
    def test_flat_and_chronology(self):
        rows = []
        for i in range(15):
            day = str(date(2026,10,1)+timedelta(days=i))
            rows.append(dict(date=day,symbol="WINV26",open=100,high=102,low=98,close=100+i%3-1,trade_count=100))
        data = samples(rows,"WIN")
        self.assertEqual(len(data),14)
        self.assertIn(0,[s[3] for s in data])
        result = evaluate(rows,"WIN")
        self.assertEqual(result["count"],5)
        for p in result["predictions"]:
            self.assertLess(p["feature_date"],p["date"])
            self.assertEqual(p["train_size"],sum(str(s[1])<p["feature_date"] for s in data))
        self.assertEqual(evaluate(rows,"WDO")["count"],0)

    def test_conflict(self):
        row = dict(date="2026-10-01",symbol="WINV26",open=100,high=102,low=98,close=101,trade_count=100)
        with self.assertRaises(ValueError):
            samples([row,dict(row,close=99)],"WIN")

if __name__ == "__main__":
    unittest.main()
