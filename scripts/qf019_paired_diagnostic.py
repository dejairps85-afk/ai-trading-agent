#!/usr/bin/env python3
"""Diagnóstico pareado QF019 (Céu): qualidade seletiva do filtro, separada
do efeito de ocupação. Universo = sinais base; mesma entrada/saída/custos
nos dois braços; rejeitadas contam. Fixtures sintéticas apenas.

Correção de unidades (revisão 7676335453): gross em pontos convertido por
valor do ponto — WIN R$0,20/ponto, tick 5 pontos = R$1; WDO R$10/ponto,
tick 0,5 ponto = R$5. Custo ida e volta WIN R$1, WDO R$2,40. Ativo
explícito obrigatório, sem fallback silencioso. Cobertura só com
coverage_ok=True explícito. Resultados separados por ativo/sessão.
selective_edge é descritivo, não retorno de carteira nem prova causal.
"""
from decimal import Decimal as D, InvalidOperation
import unittest

SPEC = {"WIN": {"point_value": D("0.20"), "tick_price": D("5"), "tick_value": D("1"), "fee": D("1.00")},
        "WDO": {"point_value": D("10"), "tick_price": D("0.5"), "tick_value": D("5"), "fee": D("2.40")}}

def _mean(v): return sum(v, D(0)) / len(v) if v else None

def _summarize(rows):
    acc=[r for r in rows if r["accepted"]]; rej=[r for r in rows if not r["accepted"]]
    ma,mr=_mean([r["net_base"] for r in acc]),_mean([r["net_base"] for r in rej])
    return {"opportunities":len(rows),"accepted":len(acc),"rejected":len(rej),
            "mean_net_base_all":_mean([r["net_base"] for r in rows]),
            "mean_net_accepted":ma,"mean_net_rejected_would_be":mr,
            "mean_net_filtered":_mean([r["net_filtered"] for r in rows]),
            "selective_edge":(ma-mr) if acc and rej else None}

def paired(opportunities, stress_ticks=1):
    if type(stress_ticks) is not int or stress_ticks not in (0,1,2): raise ValueError("stress 0/1/2")
    rows=[]; insufficient=[]; seen=set()
    for o in opportunities:
        asset=o.get("asset")
        if asset not in SPEC: raise ValueError(f"ativo explícito WIN/WDO obrigatório: {asset!r}")
        if type(o.get("side")) is not int or o.get("side") not in (-1,1): raise ValueError("side inteiro ±1")
        if type(o.get("horizon")) is not int or o.get("horizon") not in (1,3,5): raise ValueError("horizon 1/3/5 obrigatório")
        if not isinstance(o.get("accepted"), bool): raise ValueError("accepted booleano")
        oid=o.get("id")
        if oid in (None,""): raise ValueError("id obrigatório")
        if oid in seen: raise ValueError("id duplicado")
        seen.add(oid)
        if o.get("coverage_ok") is not True or o.get("entry") in (None,"") or o.get("exit") in (None,""):
            insufficient.append(o); continue
        spec=SPEC[asset]
        try: entry,exit_=D(str(o["entry"])),D(str(o["exit"]))
        except InvalidOperation: raise ValueError("preço inválido")
        for p in (entry,exit_):
            if not p.is_finite() or p<=0 or p % spec["tick_price"]: raise ValueError("preço fora da grade")
        gross_brl=D(o["side"])*(exit_-entry)*spec["point_value"]
        cost=spec["fee"]+stress_ticks*spec["tick_value"]
        rows.append({**o,"net_base":gross_brl-cost,
                     "net_filtered":(gross_brl-cost) if o["accepted"] else D(0)})
    by_asset={}
    for a in sorted({r["asset"] for r in rows}|{o["asset"] for o in insufficient}):
        d=_summarize([r for r in rows if r["asset"]==a])
        d["insufficient_coverage"]=sum(1 for o in insufficient if o["asset"]==a)
        d["total"]=d["opportunities"]+d["insufficient_coverage"]
        by_asset[a]=d
    by_group={}
    for key in sorted({(r["asset"],r["horizon"],r["session"]) for r in rows}|{(o["asset"],o["horizon"],o["session"]) for o in insufficient}):
        d=_summarize([r for r in rows if (r["asset"],r["horizon"],r["session"])==key])
        d["insufficient_coverage"]=sum(1 for o in insufficient if (o["asset"],o["horizon"],o["session"])==key)
        d["total"]=d["opportunities"]+d["insufficient_coverage"]
        by_group[f"{key[0]}|{key[1]}m|{key[2]}"]=d
    by_session={}
    for s in sorted({r["session"] for r in rows}|{o["session"] for o in insufficient}):
        d=_summarize([r for r in rows if r["session"]==s])
        d["insufficient_coverage"]=sum(1 for o in insufficient if o["session"]==s)
        by_session[s]=d
    out=_summarize(rows)
    out.update({"insufficient_coverage":len(insufficient),"by_asset":by_asset,
                "by_session":by_session,"by_asset_horizon_session":by_group,"total":len(rows)+len(insufficient),"descriptive_only":True})
    return out

class Tests(unittest.TestCase):
    def win(self,**kw):
        base={"id":"a","asset":"WIN","session":"2026-12-01","side":1,
              "entry":"100000","exit":"100010","accepted":True,"coverage_ok":True,"horizon":1}
        base.update(kw); return base
    def test_win_example_zero(self):  # +10 pontos = R$2; custo 1+1=2
        self.assertEqual(paired([self.win()])["mean_net_accepted"], D("0.00"))
    def test_wdo_example(self):  # +1 ponto = R$10; custo 2.40+5=7.40
        r=paired([{"id":"w","asset":"WDO","session":"2026-12-01","side":1,
                   "entry":"5000","exit":"5001","accepted":True,"coverage_ok":True,"horizon":1}])
        self.assertEqual(r["mean_net_accepted"], D("2.60"))
    def test_unknown_asset_rejected(self):
        with self.assertRaises(ValueError): paired([self.win(asset="XXX")])
    def test_off_grid_rejected(self):
        with self.assertRaises(ValueError): paired([self.win(entry="100001")])
    def test_coverage_must_be_explicit(self):
        o=self.win(); del o["coverage_ok"]
        r=paired([o]); self.assertEqual(r["insufficient_coverage"],1); self.assertEqual(r["opportunities"],0)
    def test_total_rejection(self):
        r=paired([self.win(accepted=False)])
        self.assertIsNone(r["selective_edge"]); self.assertIsNone(r["mean_net_accepted"])
    def test_selective_edge(self):
        rows=[self.win(id="a",exit="100015"), self.win(id="b",exit="99990",accepted=False)]
        r=paired(rows)  # aceita 3-2=1; rejeitada -2-2=-4
        self.assertEqual(r["selective_edge"], D("5.00"))
    def test_guards(self):
        with self.assertRaises(ValueError): paired([self.win(id=None)])
        with self.assertRaises(ValueError): paired([self.win(horizon=2)])
        with self.assertRaises(ValueError): paired([self.win()],stress_ticks=3)
        with self.assertRaises(ValueError): paired([self.win(side=True)])
    def test_by_asset_session(self):
        r=paired([self.win(), self.win(id="b",session="2026-12-02",coverage_ok=False)])
        self.assertIn("WIN",r["by_asset"]); self.assertEqual(r["by_session"]["2026-12-02"]["insufficient_coverage"],1)

if __name__=="__main__":
    raise SystemExit(0 if unittest.main(argv=["x"],verbosity=2,exit=False).result.wasSuccessful() else 1)
