import unittest
from datetime import date
from decimal import Decimal
from dataclasses import replace
from futures_lab.replay_fill_audit import SyntheticFill, audit_synthetic_fills


class ReplayFillAuditTests(unittest.TestCase):
    def fill(self, n, side, price, qty=1):
        return SyntheticFill(str(n), n, n * 100, side, qty, Decimal(price))

    def audit(self, fills, symbol="WINZ26", synthetic=True):
        return audit_synthetic_fills(symbol, date(2026, 12, 10), fills, synthetic=synthetic)

    def test_win_cost_and_drawdown(self):
        r = self.audit([self.fill(1, "BUY", "165000"), self.fill(2, "SELL", "165050"),
                        self.fill(3, "SELL", "165000"), self.fill(4, "BUY", "165025")])
        self.assertEqual(r["net_brl"], Decimal("3"))
        self.assertEqual(r["realized_drawdown_brl"], Decimal("6"))
        self.assertEqual((r["wins"], r["losses"]), (1, 1))

    def test_wdo_short_cost_multiple_contracts(self):
        r = self.audit([self.fill(1, "SELL", "5400", 2), self.fill(2, "BUY", "5399.5", 2)], "WDOF27")
        self.assertEqual(r["net_brl"], Decimal("5.20"))

    def test_empty_and_flat(self):
        self.assertEqual(self.audit([])["net_brl"], 0)
        r = self.audit([self.fill(1, "BUY", "165000"), self.fill(2, "SELL", "165005")])
        self.assertEqual(r["flat"], 1)

    def test_duplicate_and_gap(self):
        a, b = self.fill(1, "BUY", "165000"), self.fill(2, "SELL", "165005")
        for bad in (replace(b, fill_id=a.fill_id), replace(b, sequence=3), replace(b, elapsed_ms=0)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.audit([a, bad])

    def test_no_open_scaling_partial_or_reversal(self):
        a, b = self.fill(1, "BUY", "165000"), self.fill(2, "SELL", "165005")
        for fills in ([a], [a, replace(b, side="BUY")], [a, replace(b, quantity=2)]):
            with self.subTest(fills=fills), self.assertRaises(ValueError):
                self.audit(fills)

    def test_invalid_tick_and_nonfinite(self):
        for price in ("165001", "NaN", "-5", "Infinity"):
            with self.subTest(price=price), self.assertRaises(ValueError):
                self.audit([self.fill(1, "BUY", price)])

    def test_real_and_continuous_symbols_rejected(self):
        with self.assertRaises(ValueError):
            self.audit([], synthetic=False)
        with self.assertRaises(ValueError):
            self.audit([], symbol="WINFUT")


if __name__ == "__main__":
    unittest.main()
