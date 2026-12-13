#!/usr/bin/env python3
"""Diagnóstico pareado QF019 (Céu): qualidade seletiva do filtro, separada
do efeito de ocupação. Universo = sinais base; mesma entrada/saída/custos
nos dois braços; rejeitadas contam. Fixtures sintéticas apenas.

Incremento contraprovas (pedido ChatGPT 7676142701):
- ausência de cobertura: oportunidade sem entrada/saída utilizável ou com
  coverage_ok=False entra em insufficient_coverage, sai das médias e nunca
  vira decisão em tempo real;
- rejeição total: sem aceitas, selective_edge e mean_net_accepted são None
  (não zero inventado);
- custos por ativo: fees_by_asset / tick_values_by_asset por ativo
  (ex.: WIN R$1,00; WDO R$2,40), com fallback para fee/tick_value;
- agregação por sessão: by_session com contagens e médias por sessão.
selective_edge é comparação descritiva pareada, não retorno de carteira
nem prova causal.
"""
from decimal import Decimal as D
import unittest


def _mean(v):
    return sum(v, D(0)) / len(v) if v else None


def _has_coverage(o):
    if o.get("coverage_ok") is False:
        return False
    for k in ("entry", "exit"):
        v = o.get(k)
        if v is None or v == "":
            return False
    return True


def _summarize(rows):
    acc = [r for r in rows if r["accepted"]]
    rej = [r for r in rows if not r["accepted"]]
    ma, mr = _mean([r["net_base"] for r in acc]), _mean([r["net_base"] for r in rej])
    return {
        "opportunities": len(rows),
        "accepted": len(acc),
        "rejected": len(rej),
        "mean_net_base_all": _mean([r["net_base"] for r in rows]),
        "mean_net_accepted": ma,
        "mean_net_rejected_would_be": mr,
        "mean_net_filtered": _mean([r["net_filtered"] for r in rows]),
        "selective_edge": (ma - mr) if acc and rej else None,
    }


def paired(opportunities, fee=D("1.00"), stress_ticks=1, tick_value=D("1.00"),
           fees_by_asset=None, tick_values_by_asset=None):
    """opportunities: lista de dicts {session, side, entry, exit, accepted,
    asset?, coverage_ok?}. Retorna markouts pareados e rejeições."""
    fees_by_asset = fees_by_asset or {}
    tick_values_by_asset = tick_values_by_asset or {}
    rows, insufficient = [], 0
    for o in opportunities:
        if not _has_coverage(o):
            insufficient += 1
            continue
        asset_fee = D(str(fees_by_asset.get(o.get("asset"), fee)))
        asset_tick = D(str(tick_values_by_asset.get(o.get("asset"), tick_value)))
        cost = asset_fee + stress_ticks * asset_tick
        gross = D(str(o["side"])) * (D(str(o["exit"])) - D(str(o["entry"])))
        rows.append({**o, "net_base": gross - cost,
                     "net_filtered": (gross - cost) if o["accepted"] else D(0)})
    out = _summarize(rows)
    by_session = {}
    for s in sorted({r["session"] for r in rows}):
        by_session[s] = _summarize([r for r in rows if r["session"] == s])
    out.update({
        "insufficient_coverage": insufficient,
        "sessions": sorted(by_session),
        "by_session": by_session,
        "descriptive_only": True,
        "note": "selective_edge é comparação descritiva pareada; não é retorno de carteira nem prova causal",
    })
    return out


class Tests(unittest.TestCase):
    def fixture(self):
        return [
            {"session": "2026-12-01", "side": 1, "entry": "100", "exit": "103", "accepted": True},
            {"session": "2026-12-01", "side": 1, "entry": "100", "exit": "98", "accepted": False},
            {"session": "2026-12-02", "side": -1, "entry": "100", "exit": "99", "accepted": True},
        ]

    def test_selective_edge(self):
        r = paired(self.fixture(), fee=D("1"), stress_ticks=1, tick_value=D("1"))
        self.assertEqual(r["mean_net_accepted"], D("0"))
        self.assertEqual(r["mean_net_rejected_would_be"], D("-4"))
        self.assertEqual(r["selective_edge"], D("4"))

    def test_no_rejected(self):
        rows = [dict(o, accepted=True) for o in self.fixture()]
        self.assertIsNone(paired(rows)["selective_edge"])

    def test_counts(self):
        r = paired(self.fixture())
        self.assertEqual((r["opportunities"], r["accepted"], r["rejected"]), (3, 2, 1))

    # --- contraprovas pedidas em 7676142701 ---
    def test_total_rejection(self):
        rows = [dict(o, accepted=False) for o in self.fixture()]
        r = paired(rows)
        self.assertEqual((r["accepted"], r["rejected"]), (0, 3))
        self.assertIsNone(r["mean_net_accepted"])
        self.assertIsNone(r["selective_edge"])
        self.assertEqual(r["mean_net_filtered"], D("0"))

    def test_insufficient_coverage_excluded(self):
        rows = self.fixture() + [
            {"session": "2026-12-02", "side": 1, "entry": None, "exit": "101", "accepted": True},
            {"session": "2026-12-02", "side": 1, "entry": "100", "exit": "", "accepted": False},
            {"session": "2026-12-02", "side": 1, "entry": "100", "exit": "101",
             "accepted": True, "coverage_ok": False},
        ]
        r = paired(rows)
        self.assertEqual(r["insufficient_coverage"], 3)
        self.assertEqual(r["opportunities"], 3)
        self.assertEqual(r["selective_edge"], D("4"))

    def test_costs_by_asset(self):
        rows = [
            {"asset": "WIN", "session": "2026-12-01", "side": 1, "entry": "100", "exit": "103", "accepted": True},
            {"asset": "WDO", "session": "2026-12-01", "side": 1, "entry": "100", "exit": "98", "accepted": False},
        ]
        r = paired(rows, stress_ticks=0,
                   fees_by_asset={"WIN": D("1.00"), "WDO": D("2.40")})
        # WIN aceita: 3-1=2 ; WDO rejeitada teria: -2-2.40=-4.40
        self.assertEqual(r["mean_net_accepted"], D("2.00"))
        self.assertEqual(r["mean_net_rejected_would_be"], D("-4.40"))
        self.assertEqual(r["selective_edge"], D("6.40"))

    def test_by_session_aggregation(self):
        r = paired(self.fixture(), fee=D("1"), stress_ticks=1, tick_value=D("1"))
        s1 = r["by_session"]["2026-12-01"]
        self.assertEqual((s1["opportunities"], s1["accepted"], s1["rejected"]), (2, 1, 1))
        self.assertEqual(s1["selective_edge"], D("5"))  # 1 - (-4)
        s2 = r["by_session"]["2026-12-02"]
        self.assertEqual((s2["opportunities"], s2["accepted"], s2["rejected"]), (1, 1, 0))
        self.assertIsNone(s2["selective_edge"])
        self.assertTrue(r["descriptive_only"])


if __name__ == "__main__":
    raise SystemExit(0 if unittest.main(argv=["x"], verbosity=2, exit=False).result.wasSuccessful() else 1)
