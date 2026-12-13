#!/usr/bin/env python3
"""Parser TSV QF019 (Céu): painéis preço e indicador por posição, junção
por chave Date, relatório de linhas sem correspondência. Sintético."""
import unittest

def parse_panel(text, expected_cols, expected_header=None):
    lines=[l for l in text.strip().splitlines() if l.strip()]
    if not lines: raise ValueError("painel vazio")
    header=lines[0].split("\t")
    if len(header)!=expected_cols: raise ValueError(f"cabeçalho {len(header)} != {expected_cols}")
    if header[0]!="Date": raise ValueError("primeira coluna Date obrigatória")
    if expected_header and header!=expected_header: raise ValueError("cabeçalho exato divergente")
    rows={}
    for line in lines[1:]:
        parts=line.split("\t")
        if len(parts)!=expected_cols: raise ValueError("contagem de colunas")
        key=parts[0]
        if key in rows: raise ValueError("chave duplicada")
        rows[key]=parts[1:]
    return rows

def join_panels(price_text, indicator_text):
    price=parse_panel(price_text,5,["Date","Open","High","Low","Close"])      # Date Open High Low Close
    ind=parse_panel(indicator_text,5)    # Date + 4 séries por posição
    joined={k:{"ohlc":price[k],"series":ind[k]} for k in price if k in ind}
    return {"joined":joined,"price_only":sorted(set(price)-set(ind)),
            "indicator_only":sorted(set(ind)-set(price))}

class Tests(unittest.TestCase):
    def test_join_and_unmatched(self):
        p="Date\tOpen\tHigh\tLow\tClose\n2026-12-11 12:48\t100\t101\t99\t100\n2026-12-11 12:49\t100\t101\t99\t100"
        i="Date\tqf\tqf\tqf\tqf\n2026-12-11 12:48\t101\t-202\t303\t404\n2026-12-11 12:50\t1\t2\t3\t4"
        r=join_panels(p,i)
        self.assertEqual(list(r["joined"]),["2026-12-11 12:48"])
        self.assertEqual(r["joined"]["2026-12-11 12:48"]["series"],["101","-202","303","404"])
        self.assertEqual(r["price_only"],["2026-12-11 12:49"]); self.assertEqual(r["indicator_only"],["2026-12-11 12:50"])
    def test_bad_header(self):
        with self.assertRaises(ValueError): parse_panel("Date\tOpen\nx\t1",5)
    def test_duplicate_key(self):
        with self.assertRaises(ValueError): parse_panel("Date\tA\tB\tC\tD\nx\t1\t2\t3\t4\nx\t1\t2\t3\t4",5)

if __name__=="__main__":
    raise SystemExit(0 if unittest.main(argv=["x"],verbosity=2,exit=False).result.wasSuccessful() else 1)
