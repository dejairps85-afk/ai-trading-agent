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
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qf_mt5_flags_diagnostic import (  # noqa: E402
    FLAG_BUY, FLAG_SELL, diagnose_events)

COMPARATOR_VERSION = "qf-mt5-profit-comparator-v2"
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


def parse_profit_csv(path, *, symbol, session_date=None):
    """CSV Profit Trade: sym;MM/DD/YYYY;HH:MM:SS;comprador;preco;qtd;vendedor;rotulo.

    session_date=None carrega todas as datas do simbolo (o recorte por
    janela/hipotese em compare() decide); cada item guarda a data completa.
    """
    want_date = (date.fromisoformat(session_date).strftime("%m/%d/%Y")
                 if session_date else None)
    sided, no_side, counters = [], [], Counter()
    with open(path, encoding="cp1252", newline="") as f:
        for row in csv.reader(f, delimiter=";", strict=True):
            if not row or all(not c.strip() for c in row):
                continue
            if len(row) != 8:
                counters["profit_linhas_malformadas"] += 1
                continue
            sym, d, t, _buyer, p, q, _seller, label = (c.strip() for c in row)
            if sym != symbol or (want_date and d != want_date):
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
            try:
                item_date = datetime.strptime(d, "%m/%d/%Y").date().isoformat()
            except ValueError:
                counters["profit_data_invalida"] += 1
                continue
            item = {"date": item_date, "second": h * 3600 + m * 60 + s,
                    "price": price, "qty": qty}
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



def _canon_sha256(rows):
    return hashlib.sha256(json.dumps(
        sorted(rows), ensure_ascii=False).encode()).hexdigest()


def compare(mt5, profit, *, hypotheses=DEFAULT_HYPOTHESES,
            from_epoch=None, to_epoch=None):
    """Cada hipotese separadamente; Profit recortado pela mesma janela.

    Janela MT5 bruta [from_epoch, to_epoch] INCLUSIVA nos dois limites.
    Para cada shift, o recorte Profit e [from+shift, to+shift] como
    data+hora completas (sem modulo 86400): registros Profit fora do
    recorte nao entram em nenhum denominador daquela hipotese.
    Empate no topo ou zero matches = inconclusivo (sem melhor hipotese).
    """
    if not hypotheses:
        raise ValueError("declare ao menos uma hipotese de relogio")
    if (from_epoch is None) != (to_epoch is None):
        raise ValueError("from_epoch e to_epoch devem vir juntos")
    if from_epoch is not None and to_epoch < from_epoch:
        raise ValueError("to_epoch anterior a from_epoch")
    if from_epoch is None:
        epochs = [i["epoch_second"] for k in ("sided", "conflict", "no_side")
                  for i in mt5[k]]
        if not epochs:
            raise ValueError("sem negocios MT5 para derivar a janela; "
                             "declare from_epoch/to_epoch")
        from_epoch, to_epoch = min(epochs), max(epochs)
        window_declared = False
    else:
        window_declared = True

    def in_window(items):
        return [i for i in items if from_epoch <= i["epoch_second"] <= to_epoch]

    mt5_win = {k: in_window(mt5[k]) for k in ("sided", "conflict", "no_side")}
    mt5_outside = {k: len(mt5[k]) - len(mt5_win[k]) for k in mt5_win}
    results = []
    for name, shift in hypotheses:
        start = datetime.fromtimestamp(from_epoch + shift, timezone.utc)
        end = datetime.fromtimestamp(to_epoch + shift, timezone.utc)

        def stamp(i):  # data completa + segundo, sem modulo 86400
            dt = datetime.fromtimestamp(i["epoch_second"] + shift, timezone.utc)
            return (dt.date().isoformat(),
                    dt.hour * 3600 + dt.minute * 60 + dt.second)

        def profit_in_cut(items):
            out = []
            for i in items:
                dt = (datetime.fromisoformat(i["date"])
                      + timedelta(seconds=i["second"]))
                if start.replace(tzinfo=None) <= dt <= end.replace(tzinfo=None):
                    out.append(i)
            return out

        p_sided = profit_in_cut(profit["sided"])
        p_no_side = profit_in_cut(profit["no_side"])
        exact = _multiset_metrics(
            [(stamp(i), i["price"], i["qty"], i["side"]) for i in mt5_win["sided"]],
            [((i["date"], i["second"]), i["price"], i["qty"], i["side"])
             for i in p_sided])
        by_side = {}
        for side in ("BUY", "SELL"):
            by_side[side] = _multiset_metrics(
                [(stamp(i), i["price"], i["qty"]) for i in mt5_win["sided"]
                 if i["side"] == side],
                [((i["date"], i["second"]), i["price"], i["qty"])
                 for i in p_sided if i["side"] == side])
            by_side[side]["volume_mt5"] = _volume(
                [i for i in mt5_win["sided"] if i["side"] == side])
            by_side[side]["volume_profit"] = _volume(
                [i for i in p_sided if i["side"] == side])
        sem_lado = _multiset_metrics(
            [(stamp(i), i["price"], i["qty"]) for i in mt5_win["sided"]],
            [((i["date"], i["second"]), i["price"], i["qty"]) for i in p_sided])
        sem_segundo = _multiset_metrics(
            [(i["price"], i["qty"], i["side"]) for i in mt5_win["sided"]],
            [(i["price"], i["qty"], i["side"]) for i in p_sided])
        def per_second(items, keyfn):
            out = {}
            for i in items:
                out.setdefault(keyfn(i), Counter())[
                    (i["price"], i["qty"], i["side"])] += 1
            return out
        ms = per_second(mt5_win["sided"], stamp)
        ps = per_second(p_sided, lambda i: (i["date"], i["second"]))
        seconds = set(ms) | set(ps)
        apart = _multiset_metrics(
            [(stamp(i), i["price"], i["qty"])
             for i in mt5_win["conflict"] + mt5_win["no_side"]],
            [((i["date"], i["second"]), i["price"], i["qty"]) for i in p_no_side])
        results.append({
            "hypothesis": name, "shift_seconds": shift,
            "coverage": {
                "window_from_epoch": from_epoch, "window_to_epoch": to_epoch,
                "window_declared": window_declared, "limits_inclusive": True,
                "profit_cut_start": start.replace(tzinfo=None).isoformat(),
                "profit_cut_end": end.replace(tzinfo=None).isoformat(),
                "profit_loaded_sided": len(profit["sided"]),
                "profit_loaded_no_side": len(profit["no_side"]),
                "profit_in_cut_sided": len(p_sided),
                "profit_in_cut_no_side": len(p_no_side),
                "profit_excluded_by_cut": (
                    len(profit["sided"]) - len(p_sided)
                    + len(profit["no_side"]) - len(p_no_side)),
                "mt5_in_window_sided": len(mt5_win["sided"]),
                "mt5_outside_window": mt5_outside,
                "profit_cut_sha256": _canon_sha256(
                    [[i["date"], i["second"], i["price"], i["qty"],
                      i.get("side") or i.get("label")]
                     for i in p_sided + p_no_side]),
                "mt5_window_sha256": _canon_sha256(
                    [[i["epoch_second"], i["price"], i["qty"],
                      i.get("side", "CONFLICT_OR_NO_SIDE")]
                     for k in ("sided", "conflict", "no_side")
                     for i in mt5_win[k]]),
            },
            "exact_second_price_qty_side": exact,
            "by_side": by_side,
            "volume_mt5_total": _volume(mt5_win["sided"]),
            "volume_profit_total": _volume(p_sided),
            "ignoring_side": sem_lado,
            "ignoring_second": sem_segundo,
            "seconds_present_either": len(seconds),
            "seconds_exact_multiset_equal": sum(
                1 for s_ in seconds if ms.get(s_) == ps.get(s_)),
            "conflict_and_no_side_vs_profit_no_side": apart,
            "mt5_conflicts": len(mt5_win["conflict"]),
            "mt5_no_side": len(mt5_win["no_side"]),
            "profit_no_side": len(p_no_side),
        })
    top = max(r["exact_second_price_qty_side"]["matched"] for r in results)
    tied = [r["hypothesis"] for r in results
            if r["exact_second_price_qty_side"]["matched"] == top]
    if top == 0:
        best, verdict = None, "inconclusivo_zero_matches"
    elif len(tied) > 1:
        best, verdict = None, "inconclusivo_empate"
    else:
        best, verdict = tied[0], "melhor_hipotese_unica_nao_e_validacao"
    return {"version": COMPARATOR_VERSION,
            "clock": "nenhum_deslocamento_assumido_hipoteses_explicitas",
            "window": {"from_epoch": from_epoch, "to_epoch": to_epoch,
                       "declared": window_declared, "limits_inclusive": True},
            "best_hypothesis_by_matched": best,
            "best_verdict": verdict, "tied_hypotheses": tied,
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
    ap.add_argument("--from-epoch", type=int, required=False,
                    help="inicio da janela MT5 bruta (inclusivo)")
    ap.add_argument("--to-epoch", type=int, required=False,
                    help="fim da janela MT5 bruta (inclusivo)")
    ap.add_argument("--hypothesis", action="append", metavar="NOME:SHIFT_S",
                    help="repetivel; padrao: 3 hipoteses explicitas")
    ap.add_argument("--output")
    a = ap.parse_args(argv)
    if a.self_test:
        return _self_test()
    if not a.mt5_json or not a.profit_csv:
        ap.error("--mt5-json e --profit-csv sao obrigatorios (ou --self-test)")
    if a.from_epoch is None or a.to_epoch is None:
        ap.error("--from-epoch e --to-epoch sao obrigatorios: sem janela "
                 "declarada o recorte Profit por hipotese e invalido")
    hyps = DEFAULT_HYPOTHESES
    if a.hypothesis:
        hyps = tuple((h.rsplit(":", 1)[0], int(h.rsplit(":", 1)[1]))
                     for h in a.hypothesis)
    rows = json.loads(Path(a.mt5_json).read_text())
    mt5 = mt5_buckets(rows, symbol=a.symbol)
    # Todas as datas do simbolo: o recorte [from+shift, to+shift] por
    # hipotese (data completa) decide o que entra em cada denominador.
    profit = parse_profit_csv(a.profit_csv, symbol=a.symbol)
    out = compare(mt5, profit, hypotheses=hyps,
                  from_epoch=a.from_epoch, to_epoch=a.to_epoch)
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
        row(1080, off=30, vol=77),              # fora da janela declarada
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
        "WDOF27;12/15/2026;10:14:18;111;5640;99;222;Buyer",   # antes
        "WDOF27;12/15/2026;10:14:21;111;5640;98;222;Buyer",   # depois
        "WDOF27;12/16/2026;10:14:19;111;5640;97;222;Buyer",   # outra data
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
            self.assertEqual(c["mt5_negocios_com_lado"], 6)  # +1 fora da janela
            self.assertEqual(c["mt5_conflitos_buy_sell"], 1)
            self.assertEqual(c["mt5_negocios_sem_lado"], 1)
            self.assertEqual(c["mt5_cotacoes_nao_prints"], 1)
            self.assertEqual(c["mt5_estruturalmente_rejeitadas"], 1)
            self.assertEqual(c["mt5_com_lado_e_bit_desconhecido"], 6)
            self.assertEqual(self.profit["counters"]
                             ["profit_negocios_com_lado"], 7)  # 5 + antes/depois
            self.assertEqual(self.profit["counters"]["profit_sem_lado"], 2)
            self.assertEqual(self.profit["counters"]
                             ["profit_outro_simbolo_ou_data"], 2)  # DOL + 12/16

        def test_multiset_e_hipoteses(self):
            out = compare(self.mt5, self.profit,
                          from_epoch=1797329659, to_epoch=1797329660)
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
            # Recorte: Profit antes/depois fora; MT5 off=30 fora da janela.
            cov = by["raw_epoch_como_utc"]["coverage"]
            self.assertEqual(cov["profit_in_cut_sided"], 5)
            self.assertEqual(cov["profit_excluded_by_cut"], 2)
            self.assertEqual(cov["mt5_in_window_sided"], 5)
            self.assertEqual(cov["mt5_outside_window"]["sided"], 1)
            self.assertEqual(len(cov["profit_cut_sha256"]), 64)
            self.assertEqual(len(cov["mt5_window_sha256"]), 64)
            # Hipoteses +-3h: recorte Profit vazio (data+hora completas),
            # zero exato e zero ignorando segundo; sem assumir relogio.
            for name in ("utc_para_brt_menos_3h",
                         "rotulo_brt_como_utc_mais_3h"):
                self.assertEqual(by[name]["exact_second_price_qty_side"]
                                 ["matched"], 0)
                self.assertEqual(by[name]["ignoring_second"]["matched"], 0)
                self.assertEqual(by[name]["coverage"]["profit_in_cut_sided"], 0)
                self.assertEqual(by[name]["exact_second_price_qty_side"]
                                 ["profit_only"], 0)
            self.assertEqual(out["best_hypothesis_by_matched"],
                             "raw_epoch_como_utc")
            self.assertTrue(out["best_is_not_clock_validation"])
            self.assertFalse(out["gate_released"])
            # Conflito+sem lado x Profit sem lado: 2/2 a parte.
            apart = by["raw_epoch_como_utc"][
                "conflict_and_no_side_vs_profit_no_side"]
            self.assertEqual(apart["matched"], 2)
            json.dumps(out)

        def test_zero_e_empate_inconclusivos(self):
            zero = compare(self.mt5, self.profit,
                           hypotheses=(("a", 3600), ("b", -3600)),
                           from_epoch=1797329659, to_epoch=1797329660)
            self.assertIsNone(zero["best_hypothesis_by_matched"])
            self.assertEqual(zero["best_verdict"], "inconclusivo_zero_matches")
            tie = compare(self.mt5, self.profit,
                          hypotheses=(("a", 0), ("b", 0)),
                          from_epoch=1797329659, to_epoch=1797329660)
            self.assertIsNone(tie["best_hypothesis_by_matched"])
            self.assertEqual(tie["best_verdict"], "inconclusivo_empate")
            self.assertEqual(tie["tied_hypotheses"], ["a", "b"])

        def test_janela_invalida_recusa(self):
            with self.assertRaises(ValueError):
                compare(self.mt5, self.profit, from_epoch=1797329659)
            with self.assertRaises(ValueError):
                compare(self.mt5, self.profit, from_epoch=2, to_epoch=1)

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
