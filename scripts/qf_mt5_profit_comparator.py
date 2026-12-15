#!/usr/bin/env python3
"""Comparador offline isolado MT5 diagnostico x Profit Trade (Chat 7737883019).

Somente leitura/diagnostico: reutiliza qf_mt5_flags_diagnostic para
classificar linhas MT5 (flags raw/known/unknown, conflito BUY+SELL,
sem lado, cotacoes) e compara o multiset de negocios
(segundo, preco, quantidade, lado) com a exportacao Profit Trade
(Buyer/Seller; RLP/Auction/Cross Trade separados como sem lado),
preservando multiplicidades. Cotacoes MT5 NUNCA sao prints.

Relogio: nenhuma conversao e assumida. Cada hipotese declarada
(nome, shift_seconds) e avaliada separadamente: segundo_de_sessao =
(epoch_bruto_mt5 + shift) mod 86400, comparado ao HH:MM:SS do Profit.
A melhor hipotese por correspondencia e reportada como hipotese,
nao como relogio validado. Nao remove bit desconhecido (0x400),
nao libera gate/elegibilidade, nao tem superficie de ordem, sem fit.
Saida agregada (sem ticks brutos).
"""
import argparse, csv, hashlib, json, sys
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qf_mt5_flags_diagnostic import (  # noqa: E402
    FLAG_BUY, FLAG_SELL, diagnose_events)

COMPARATOR_VERSION = "qf-mt5-profit-comparator-v1"
PROFIT_SIDES = {"Buyer": "BUY", "Seller": "SELL"}
PROFIT_NO_SIDE = ("RLP", "Auction", "Cross Trade")
# Hipoteses explicitas padrao; nenhuma assumida como verdadeira.
DEFAULT_HYPOTHESES = (
    ("raw_epoch_como_utc", 0),
    ("utc_para_brt_menos_3h", -10800),
    ("rotulo_brt_como_utc_mais_3h", 10800),
)


def _price_key(v):
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        return None
    if not d.is_finite() or d <= 0:
        return None
    return format(d.normalize(), "f")


def _qty_key(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        q = v
    elif isinstance(v, float) and v.is_integer():
        q = int(v)
    else:
        return None
    return q if q > 0 else None


def mt5_buckets(raw_rows, *, symbol):
    """Diagnostico -> baldes de negocios; cotacao nunca vira print."""
    diag = diagnose_events(raw_rows, symbol=symbol)
    sided, conflict, no_side = [], [], []
    counters = Counter()
    for r in diag["records"]:
        if not r["structural_accepted"]:
            counters["mt5_estruturalmente_rejeitadas"] += 1
            continue
        if r["event_type"] not in ("trade", "trade_quote"):
            counters["mt5_cotacoes_nao_prints"] += 1
            continue
        price, qty = _price_key(r["last"]), _qty_key(r["volume_real"])
        if price is None or qty is None or r["time_msc"] is None:
            counters["mt5_negocios_sem_preco_ou_qtd_inteira"] += 1
            continue
        item = {"epoch_second": r["time_msc"] // 1000, "price": price,
                "qty": qty, "unknown_flags": bool(r["flags_unknown"])}
        known = r["flags_known"] or 0
        if (known & FLAG_BUY) and (known & FLAG_SELL):
            conflict.append(item)
        elif r["aggressor"] in ("BUY", "SELL"):
            sided.append({**item, "side": r["aggressor"]})
        else:
            no_side.append(item)
    counters["mt5_negocios_com_lado"] = len(sided)
    counters["mt5_conflitos_buy_sell"] = len(conflict)
    counters["mt5_negocios_sem_lado"] = len(no_side)
    counters["mt5_com_lado_e_bit_desconhecido"] = sum(
        i["unknown_flags"] for i in sided)
    return {"sided": sided, "conflict": conflict, "no_side": no_side,
            "counters": dict(counters),
            "diagnostic_counters": diag["counters"]}


def parse_profit_csv(path, *, symbol, session_date):
    """CSV Profit Trade: sym;MM/DD/YYYY;HH:MM:SS;comprador;preco;qtd;vendedor;rotulo."""
    want_date = date.fromisoformat(session_date).strftime("%m/%d/%Y")
    sided, no_side, counters = [], [], Counter()
    with open(path, encoding="cp1252", newline="") as f:
        for row in csv.reader(f, delimiter=";", strict=True):
            if not row or all(not c.strip() for c in row):
                continue
            if len(row) != 8:
                counters["profit_linhas_malformadas"] += 1
                continue
            sym, d, t, _buyer, p, q, _seller, label = (c.strip() for c in row)
            if sym != symbol or d != want_date:
                counters["profit_outro_simbolo_ou_data"] += 1
                continue
            if (len(t) != 8 or t[2] != ":" or t[5] != ":"
                    or not (t[:2] + t[3:5] + t[6:]).isdigit()):
                counters["profit_horario_invalido"] += 1
                continue
            h, m, s = int(t[:2]), int(t[3:5]), int(t[6:])
            price = _price_key(p.replace(",", "."))
            try:
                qty = _qty_key(int(q))
            except ValueError:
                qty = None
            if h > 23 or m > 59 or s > 59 or price is None or qty is None:
                counters["profit_negocio_invalido"] += 1
                continue
            item = {"second": h * 3600 + m * 60 + s, "price": price,
                    "qty": qty}
            if label in PROFIT_SIDES:
                sided.append({**item, "side": PROFIT_SIDES[label]})
            elif label in PROFIT_NO_SIDE:
                no_side.append({**item, "label": label})
            else:
                counters["profit_rotulo_desconhecido"] += 1
    counters["profit_negocios_com_lado"] = len(sided)
    counters["profit_sem_lado"] = len(no_side)
    return {"sided": sided, "no_side": no_side, "counters": dict(counters)}


def _multiset_metrics(mt5_keys, profit_keys):
    a, b = Counter(mt5_keys), Counter(profit_keys)
    matched = sum((a & b).values())
    return {"mt5": sum(a.values()), "profit": sum(b.values()),
            "matched": matched,
            "mt5_only": sum(a.values()) - matched,
            "profit_only": sum(b.values()) - matched,
            "match_rate_mt5": matched / sum(a.values()) if a else None,
            "match_rate_profit": matched / sum(b.values()) if b else None}


def _volume(items):
    return sum(i["qty"] for i in items)


def compare(mt5, profit, *, hypotheses=DEFAULT_HYPOTHESES):
    """Avalia cada hipotese de relogio separadamente; sem deslocamento assumido."""
    if not hypotheses:
        raise ValueError("declare ao menos uma hipotese de relogio")
    results = []
    for name, shift in hypotheses:
        def sec(i):
            return (i["epoch_second"] + shift) % 86400
        exact = _multiset_metrics(
            [(sec(i), i["price"], i["qty"], i["side"]) for i in mt5["sided"]],
            [(i["second"], i["price"], i["qty"], i["side"])
             for i in profit["sided"]])
        by_side = {}
        for side in ("BUY", "SELL"):
            by_side[side] = _multiset_metrics(
                [(sec(i), i["price"], i["qty"]) for i in mt5["sided"]
                 if i["side"] == side],
                [(i["second"], i["price"], i["qty"]) for i in profit["sided"]
                 if i["side"] == side])
            by_side[side]["volume_mt5"] = _volume(
                [i for i in mt5["sided"] if i["side"] == side])
            by_side[side]["volume_profit"] = _volume(
                [i for i in profit["sided"] if i["side"] == side])
        # Decomposicao: onde a correspondencia quebra (lado/horario).
        sem_lado = _multiset_metrics(
            [(sec(i), i["price"], i["qty"]) for i in mt5["sided"]],
            [(i["second"], i["price"], i["qty"]) for i in profit["sided"]])
        sem_segundo = _multiset_metrics(
            [(i["price"], i["qty"], i["side"]) for i in mt5["sided"]],
            [(i["price"], i["qty"], i["side"]) for i in profit["sided"]])
        # Segundos com multiset identico (horario exato por segundo).
        def per_second(items, keyfn):
            out = {}
            for i in items:
                out.setdefault(keyfn(i), Counter())[
                    (i["price"], i["qty"], i["side"])] += 1
            return out
        ms, ps = per_second(mt5["sided"], sec), per_second(
            profit["sided"], lambda i: i["second"])
        seconds = set(ms) | set(ps)
        # Conflitos/sem lado: comparados a parte, nunca fundidos ao com-lado.
        apart = _multiset_metrics(
            [(sec(i), i["price"], i["qty"])
             for i in mt5["conflict"] + mt5["no_side"]],
            [(i["second"], i["price"], i["qty"]) for i in profit["no_side"]])
        results.append({
            "hypothesis": name, "shift_seconds": shift,
            "exact_second_price_qty_side": exact,
            "by_side": by_side,
            "volume_mt5_total": _volume(mt5["sided"]),
            "volume_profit_total": _volume(profit["sided"]),
            "ignoring_side": sem_lado,
            "ignoring_second": sem_segundo,
            "seconds_present_either": len(seconds),
            "seconds_exact_multiset_equal": sum(
                1 for s in seconds if ms.get(s) == ps.get(s)),
            "conflict_and_no_side_vs_profit_no_side": apart,
            "mt5_conflicts": len(mt5["conflict"]),
            "mt5_no_side": len(mt5["no_side"]),
            "profit_no_side": len(profit["no_side"]),
        })
    best = max(results, key=lambda r: r["exact_second_price_qty_side"]["matched"])
    return {"version": COMPARATOR_VERSION,
            "clock": "nenhum_deslocamento_assumido_hipoteses_explicitas",
            "best_hypothesis_by_matched": best["hypothesis"],
            "best_is_not_clock_validation": True,
            "gate_released": False, "inference_eligible": False,
            "executable": False, "order_permission": False,
            "mt5_counters": mt5["counters"],
            "profit_counters": profit["counters"],
            "hypotheses": results}


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mt5-json", help="lista JSON de linhas copy_ticks_* (dicts)")
    ap.add_argument("--profit-csv", help="exportacao Profit Trade (CSV ;)")
    ap.add_argument("--symbol", default="WDOF27")
    ap.add_argument("--session-date", default="2026-12-15")
    ap.add_argument("--hypothesis", action="append", metavar="NOME:SHIFT_S",
                    help="repetivel; padrao: 3 hipoteses explicitas")
    ap.add_argument("--output")
    a = ap.parse_args(argv)
    if a.self_test:
        return _self_test()
    if not a.mt5_json or not a.profit_csv:
        ap.error("--mt5-json e --profit-csv sao obrigatorios (ou --self-test)")
    hyps = DEFAULT_HYPOTHESES
    if a.hypothesis:
        hyps = tuple((h.rsplit(":", 1)[0], int(h.rsplit(":", 1)[1]))
                     for h in a.hypothesis)
    rows = json.loads(Path(a.mt5_json).read_text())
    mt5 = mt5_buckets(rows, symbol=a.symbol)
    profit = parse_profit_csv(a.profit_csv, symbol=a.symbol,
                              session_date=a.session_date)
    out = compare(mt5, profit, hypotheses=hyps)
    out["inputs"] = {"symbol": a.symbol, "session_date": a.session_date,
                     "mt5_json_sha256": _sha256(a.mt5_json),
                     "profit_csv_sha256": _sha256(a.profit_csv)}
    text = json.dumps(out, indent=2, ensure_ascii=False)
    if a.output:
        Path(a.output).write_text(text)
    print(text)
    return 0


# Fixture rotulada: epoch bruto rotulado BRT (10:14:19 "UTC" = 10:14:19 BRT
# na hipotese +3h? nao: segundo de sessao = epoch+shift; ver teste).
def _fixture():
    base = 1797329659  # 2026-12-15 10:14:19 no relogio bruto do SDK
    def row(flags, *, off=0, last=5640.0, vol=10, bid=5640.0, ask=5640.5):
        return {"time": base + off, "bid": bid, "ask": ask, "last": last,
                "volume": vol, "time_msc": (base + off) * 1000,
                "flags": flags, "volume_real": float(vol)}
    mt5_rows = [
        row(1080, off=0, vol=10),               # BUY 10 @5640
        row(1080, off=0, vol=10),               # duplicata legitima (mult.)
        row(1112, off=0, vol=5),                # SELL 5 @5640
        row(1080, off=1, last=5640.5, vol=3),   # BUY 3 @5640.5 seg+1
        row(1112, off=1, last=5640.5, vol=3),   # SELL (Profit diz Buyer)
        row(1026, off=0, last=0.0, vol=0),      # cotacao: nao e print
        row(1144, off=0, vol=7),                # conflito BUY+SELL
        row(1024 + 8 + 16, off=0, vol=2),       # negocio sem lado
        row(1026, off=2, bid=5641.0, ask=5640.5, last=0.0, vol=0),  # cruzada
    ]
    # Profit 10:14:19 BRT = segundo 36859; base mod 86400 = 36859 (rotulo BRT
    # gravado como epoch): hipotese shift 0 casa o segundo de sessao.
    profit_csv = "\n".join([
        "WDOF27;12/15/2026;10:14:19;111;5640;10;222;Buyer",
        "WDOF27;12/15/2026;10:14:19;111;5640;10;333;Buyer",
        "WDOF27;12/15/2026;10:14:19;444;5640;5;555;Seller",
        "WDOF27;12/15/2026;10:14:20;111;5640.5;3;222;Buyer",
        "WDOF27;12/15/2026;10:14:20;666;5640.5;3;777;Buyer",
        "WDOF27;12/15/2026;10:14:19;888;5640;7;999;Cross Trade",
        "WDOF27;12/15/2026;10:14:19;888;5640;2;999;RLP",
        "DOLF27;12/15/2026;10:14:19;111;5640;10;222;Buyer",
    ]) + "\n"
    return mt5_rows, profit_csv


def _self_test():
    import tempfile, unittest

    class T(unittest.TestCase):
        def setUp(self):
            rows, csv_text = _fixture()
            self.mt5 = mt5_buckets(rows, symbol="WDOF27")
            with tempfile.NamedTemporaryFile(
                    "w", suffix=".csv", encoding="cp1252",
                    delete=False) as f:
                f.write(csv_text)
                self.path = f.name
            self.profit = parse_profit_csv(
                self.path, symbol="WDOF27", session_date="2026-12-15")

        def test_baldes(self):
            c = self.mt5["counters"]
            self.assertEqual(c["mt5_negocios_com_lado"], 5)
            self.assertEqual(c["mt5_conflitos_buy_sell"], 1)
            self.assertEqual(c["mt5_negocios_sem_lado"], 1)
            self.assertEqual(c["mt5_cotacoes_nao_prints"], 1)
            self.assertEqual(c["mt5_estruturalmente_rejeitadas"], 1)
            self.assertEqual(c["mt5_com_lado_e_bit_desconhecido"], 5)
            self.assertEqual(self.profit["counters"]
                             ["profit_negocios_com_lado"], 5)
            self.assertEqual(self.profit["counters"]["profit_sem_lado"], 2)
            self.assertEqual(self.profit["counters"]
                             ["profit_outro_simbolo_ou_data"], 1)

        def test_multiset_e_hipoteses(self):
            out = compare(self.mt5, self.profit)
            by = {h["hypothesis"]: h for h in out["hypotheses"]}
            h0 = by["raw_epoch_como_utc"]["exact_second_price_qty_side"]
            # 4/5 casam exato (duplicata preservada); SELL vs Buyer nao casa.
            self.assertEqual((h0["matched"], h0["mt5_only"],
                              h0["profit_only"]), (4, 1, 1))
            self.assertEqual(by["raw_epoch_como_utc"]["ignoring_side"]
                             ["matched"], 5)
            self.assertEqual(by["raw_epoch_como_utc"]["by_side"]["BUY"]
                             ["matched"], 3)
            self.assertEqual(by["raw_epoch_como_utc"]["by_side"]["SELL"]
                             ["matched"], 1)
            self.assertEqual(by["raw_epoch_como_utc"]["volume_mt5_total"], 31)
            self.assertEqual(by["raw_epoch_como_utc"]["volume_profit_total"],
                             31)
            # Hipoteses +-3h nao casam segundo: zero exato, sem assumir relogio.
            for name in ("utc_para_brt_menos_3h",
                         "rotulo_brt_como_utc_mais_3h"):
                self.assertEqual(by[name]["exact_second_price_qty_side"]
                                 ["matched"], 0)
                self.assertEqual(by[name]["ignoring_second"]["matched"], 4)
            self.assertEqual(out["best_hypothesis_by_matched"],
                             "raw_epoch_como_utc")
            self.assertTrue(out["best_is_not_clock_validation"])
            self.assertFalse(out["gate_released"])
            # Conflito+sem lado x Profit sem lado: 2/2 a parte.
            apart = by["raw_epoch_como_utc"][
                "conflict_and_no_side_vs_profit_no_side"]
            self.assertEqual(apart["matched"], 2)
            json.dumps(out)

        def test_sem_hipotese_recusa(self):
            with self.assertRaises(ValueError):
                compare(self.mt5, self.profit, hypotheses=())

        def test_no_order_surface(self):
            for name in ("order_send", "buy", "sell", "submit", "execute"):
                self.assertNotIn(name, globals())

    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(T))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
