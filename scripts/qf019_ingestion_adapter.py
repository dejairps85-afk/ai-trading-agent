#!/usr/bin/env python3
"""Adaptador de ingestão QF019 (Céu): linhas exportadas (timestamp, asset,
open, base_signal, filtered_signal) -> oportunidades do diagnóstico pareado.
Sintético enquanto fonte pendente; zero habilitado != falta de cobertura."""
from decimal import Decimal as D
import unittest

def to_opportunities(rows, horizon=1):
    # rows ordenadas por timestamp; entrada próxima abertura, saída horizon depois
    ops=[]
    for i,r in enumerate(rows):
        if r["base_signal"]==0: continue
        entry_idx, exit_idx = i+1, i+1+horizon
        covered = exit_idx < len(rows)
        ops.append({"id":f"{r['asset']}-{r['timestamp']}-{horizon}m","asset":r["asset"],
                    "session":str(r["timestamp"])[:10],"side":r["base_signal"],
                    "accepted": r["filtered_signal"]==r["base_signal"],
                    "horizon":horizon,"coverage_ok":covered,
                    "entry": rows[entry_idx]["open"] if covered else None,
                    "exit": rows[exit_idx]["open"] if covered else None})
    return ops

class Tests(unittest.TestCase):
    def rows(self):
        return [{"timestamp":f"2026-12-11T12:{48+i:02d}:00-03:00","asset":"WIN",
                 "open":str(100000+5*i),"base_signal":b,"filtered_signal":f}
                for i,(b,f) in enumerate([(0,0),(1,0),(-1,-1),(0,0),(1,1)])]
    def test_zero_skipped_rejected_kept(self):
        ops=to_opportunities(self.rows())
        self.assertEqual(len(ops),3); self.assertFalse(ops[0]["accepted"]); self.assertTrue(ops[1]["accepted"])
    def test_next_open_entry(self):
        ops=to_opportunities(self.rows())
        self.assertEqual(ops[0]["entry"],"100010")  # abertura do minuto seguinte
    def test_missing_exit_not_covered(self):
        ops=to_opportunities(self.rows(),horizon=5)
        self.assertTrue(all(not o["coverage_ok"] for o in ops))

if __name__=="__main__":
    raise SystemExit(0 if unittest.main(argv=["x"],verbosity=2,exit=False).result.wasSuccessful() else 1)
