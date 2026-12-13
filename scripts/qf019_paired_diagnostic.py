#!/usr/bin/env python3
"""Diagnóstico pareado QF019 (Céu): qualidade seletiva do filtro, separada
do efeito de ocupação. Universo = sinais base; mesma entrada/saída/custos
nos dois braços; rejeitadas contam. Fixtures sintéticas apenas."""
from decimal import Decimal as D
import unittest

def paired(opportunities, fee=D("1.00"), stress_ticks=1, tick_value=D("1.00")):
    """opportunities: lista de dicts {session, side, entry, exit, accepted}
    Retorna markouts pareados base vs filtrado e rejeições."""
    cost = fee + stress_ticks * tick_value
    rows = []
    for o in opportunities:
        gross = D(o["side"]) * (D(o["exit"]) - D(o["entry"]))
        rows.append({**o, "net_base": gross - cost,
                     "net_filtered": (gross - cost) if o["accepted"] else D(0)})
    acc = [r for r in rows if r["accepted"]]
    rej = [r for r in rows if not r["accepted"]]
    def mean(v): return sum(v, D(0)) / len(v) if v else None
    return {
        "opportunities": len(rows), "accepted": len(acc), "rejected": len(rej),
        "mean_net_base_all": mean([r["net_base"] for r in rows]),
        "mean_net_accepted": mean([r["net_base"] for r in acc]),
        "mean_net_rejected_would_be": mean([r["net_base"] for r in rej]),
        "selective_edge": (mean([r["net_base"] for r in acc]) - mean([r["net_base"] for r in rej]))
                          if acc and rej else None,
        "sessions": sorted({r["session"] for r in rows}),
    }

class Tests(unittest.TestCase):
    def fixture(self):
        return [
            {"session": "2026-12-01", "side": 1, "entry": "100", "exit": "103", "accepted": True},
            {"session": "2026-12-01", "side": 1, "entry": "100", "exit": "98", "accepted": False},
            {"session": "2026-12-02", "side": -1, "entry": "100", "exit": "99", "accepted": True},
        ]
    def test_selective_edge(self):
        r = paired(self.fixture(), fee=D("1"), stress_ticks=1, tick_value=D("1"))
        # aceitas líquidas: 3-2=1, 1-2=-1 média 0; rejeitada: -2-2=-4
        self.assertEqual(r["mean_net_accepted"], D("0"))
        self.assertEqual(r["mean_net_rejected_would_be"], D("-4"))
        self.assertEqual(r["selective_edge"], D("4"))
    def test_no_rejected(self):
        rows = [dict(o, accepted=True) for o in self.fixture()]
        self.assertIsNone(paired(rows)["selective_edge"])
    def test_counts(self):
        r = paired(self.fixture())
        self.assertEqual((r["opportunities"], r["accepted"], r["rejected"]), (3, 2, 1))

if __name__ == "__main__":
    raise SystemExit(0 if unittest.main(argv=["x"], verbosity=2, exit=False).result.wasSuccessful() else 1)
