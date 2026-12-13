#!/usr/bin/env python3
"""Adaptador de ingestão QF019 (Céu) v2: valida minutos consecutivos por
ativo/sessão, timestamps únicos, entrada t+1, saída t+1+h, elegibilidade
explícita. Lacuna/virada = sem cobertura, nunca abertura de outro ativo."""
from datetime import datetime, timedelta
import unittest
MIN=timedelta(minutes=1)

def to_opportunities(rows, horizon=1):
    if type(horizon) is not int or horizon not in (1,3,5): raise ValueError("horizon 1/3/5")
    seen=set(); by={}
    for r in rows:
        t=datetime.fromisoformat(r["timestamp"])
        if t.utcoffset() is None: raise ValueError("timestamp com fuso explícito")
        key=(r["asset"],r.get("contract"),t)
        if key in seen: raise ValueError("timestamp duplicado")
        seen.add(key); by[key]=r
        if r["base_signal"] not in (-1,0,1) or type(r["base_signal"]) is not int: raise ValueError("sinal inválido")
        if type(r["filtered_signal"]) is not int or r["filtered_signal"] not in (0,r["base_signal"]): raise ValueError("filtro só rejeita")
    ops=[]
    for r in rows:
        if r["base_signal"]==0: continue
        t=datetime.fromisoformat(r["timestamp"])
        need=[t+k*MIN for k in range(1,horizon+2)]
        covered = r.get("eligible") is True and 915 <= t.hour*100+t.minute < 1355 and all((r["asset"],r.get("contract"),x) in by and x.date()==t.date() for x in need) and need[-1].hour*100+need[-1].minute <= 1400
        ops.append({"id":f"{r['asset']}-{r['timestamp']}-{horizon}m","asset":r["asset"],
            "session":str(t.date()),"side":r["base_signal"],
            "accepted":r["filtered_signal"]==r["base_signal"],"horizon":horizon,
            "coverage_ok":covered,
            "entry":by[(r["asset"],r.get("contract"),need[0])]["open"] if covered else None,
            "exit":by[(r["asset"],r.get("contract"),need[-1])]["open"] if covered else None})
    return ops

class Tests(unittest.TestCase):
    def rows(self):
        return [{"timestamp":f"2026-12-11T12:{48+i:02d}:00-03:00","asset":"WIN",
                 "open":str(100000+5*i),"base_signal":b,"filtered_signal":f,"eligible":True}
                for i,(b,f) in enumerate([(0,0),(1,0),(-1,-1),(0,0),(1,1)])]
    def test_basic(self):
        ops=to_opportunities(self.rows()); self.assertEqual(len(ops),3); self.assertEqual(ops[0]["entry"],"100010")
    def test_gap_not_covered(self):
        rows=self.rows(); del rows[2]
        self.assertFalse(to_opportunities(rows)[0]["coverage_ok"])
    def test_interleaved_asset(self):
        rows=self.rows()+[{"timestamp":"2026-12-11T12:50:00-03:00","asset":"WDO","open":"5000",
                           "base_signal":0,"filtered_signal":0,"eligible":True}]
        self.assertEqual(to_opportunities(rows)[0]["entry"],"100010")
    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError): to_opportunities(self.rows()+[self.rows()[0]])
    def test_not_eligible(self):
        rows=self.rows(); rows[1]["eligible"]=False
        self.assertFalse(to_opportunities(rows)[0]["coverage_ok"])
    def test_invalid_signal(self):
        rows=self.rows(); rows[1]["base_signal"]=2
        with self.assertRaises(ValueError): to_opportunities(rows)

if __name__=="__main__":
    raise SystemExit(0 if unittest.main(argv=["x"],verbosity=2,exit=False).result.wasSuccessful() else 1)
