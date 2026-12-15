#!/usr/bin/env python3
"""Serializador de captura verificada p/ replay MQL5 (Chat 7749773368).

Converte capturas privadas WDOF27/DOLF27 (JSON/CSV/NPZ, campos
copy_ticks_*: time,bid,ask,last,volume,time_msc,flags,volume_real)
num arquivo texto deterministico que o leitor MQL5
(mt5/QF_CaptureReader.mqh) ingere em OnInit/mode math calculations,
SEM usar ticks do ativador do Testador como fonte. Rotulo explicito:
replay de captura real offline, NAO backtest nativo de fluxo.

Preserva ordem de captura dentro de cada simbolo (regressao de
time_msc reprova), multiplicidades e duplicatas legitimas (nada e
deduplicado), flags brutas (unknown contado, nunca removido).
Mini/cheio sao intercalados causalmente por (time_msc,time,role,
indice original). Manifesto com contagens/volumes inteiros exatos,
histograma de flags, timestamps distintos, hashes da fonte e das
linhas canonicas e pin externo opcional fail-closed. Comparador de
qualidade da captura confere as estatisticas emitidas pelo leitor
MQL5 com igualdade exata. Sem fit, sem pesos, sem ordens; dados
brutos ficam na VM (nada aqui publica captura).
"""
import argparse, csv, hashlib, io, json, math, os, sys
from collections import Counter
from datetime import date

VERSION = "qf-mt5-capture-serializer-v1"
SCHEMA = "qf-capture-v1"
LABEL = "replay_captura_real_offline_nao_backtest_nativo"
FIELDS = ("time", "bid", "ask", "last", "volume", "time_msc",
          "flags", "volume_real")
INT_FIELDS = ("time", "volume", "time_msc", "flags")
KNOWN_MASK = 0x7E


def _num(v, field):
    if isinstance(v, bool) or v is None:
        raise ValueError("campo %s invalido: %r" % (field, v))
    if isinstance(v, str):
        v = float(v)
    v = float(v)
    if not math.isfinite(v):
        raise ValueError("campo %s nao finito" % field)
    return v


def normalize(rows):
    """Valida campos/tipos; ordem e multiplicidades preservadas."""
    out = []
    for i, r in enumerate(rows):
        if not isinstance(r, dict):
            raise ValueError("linha %d nao e objeto" % i)
        extra = set(r) - set(FIELDS)
        missing = set(FIELDS) - set(r)
        if missing or extra:
            raise ValueError("linha %d campos faltando=%s extras=%s"
                             % (i, sorted(missing), sorted(extra)))
        row = {}
        for f in FIELDS:
            v = _num(r[f], f)
            if f in INT_FIELDS:
                if v != int(v):
                    raise ValueError("linha %d %s nao inteiro" % (i, f))
                row[f] = int(v)
            else:
                row[f] = v
        out.append(row)
    if not out:
        raise ValueError("captura vazia")
    for a, b in zip(out, out[1:]):
        if b["time_msc"] < a["time_msc"]:
            raise ValueError("regressao time_msc %d -> %d (ordem de "
                             "captura nao reordenada)" % (a["time_msc"],
                                                          b["time_msc"]))
    return out


def load_capture(path):
    """JSON (lista ou {rows:[...]}), CSV com cabecalho, ou NPZ
    (array estruturado unico, blocos estruturados ou arrays por
    campo; allow_pickle=False sempre). Retorna (rows, sha256_fonte).
    """
    with open(path, "rb") as f:
        raw = f.read()
    sha = hashlib.sha256(raw).hexdigest()
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        data = json.loads(raw.decode("utf-8"))
        rows = data["rows"] if isinstance(data, dict) else data
    elif ext == ".csv":
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))
    elif ext == ".npz":
        rows = _load_npz(path)
    else:
        raise ValueError("formato nao suportado: %s (json/csv/npz)" % ext)
    return normalize(rows), sha


def _load_npz(path):
    import numpy as np
    rows = []
    with np.load(path, allow_pickle=False) as z:
        names = list(z.files)
        structured = [n for n in names
                      if z[n].dtype.names]
        if structured:
            for n in structured:      # blocos na ordem do arquivo
                arr = z[n]
                if set(arr.dtype.names) != set(FIELDS):
                    raise ValueError("NPZ %s campos %s" % (n, arr.dtype.names))
                for rec in arr:
                    rows.append({f: rec[f].item() for f in FIELDS})
        elif set(names) == set(FIELDS):
            n = len(z["time"])
            if any(len(z[f]) != n for f in FIELDS):
                raise ValueError("NPZ arrays por campo com tamanhos distintos")
            for i in range(n):
                rows.append({f: z[f][i].item() for f in FIELDS})
        else:
            raise ValueError("NPZ sem array estruturado nem campos exatos: %s"
                             % names)
    return rows


def canonical_lines(role, symbol, rows):
    lines = []
    for r in rows:
        lines.append("%s,%s,%d,%d,%.17g,%.17g,%.17g,%d,%.17g,%d" % (
            role, symbol, r["time"], r["time_msc"], r["bid"], r["ask"],
            r["last"], r["volume"], r["volume_real"], r["flags"]))
    return lines


def role_stats(rows):
    vol_real = [r["volume_real"] for r in rows]
    return {
        "rows": len(rows),
        "volume_sum": sum(r["volume"] for r in rows),
        "volume_real_sum": (int(sum(vol_real))
                            if all(v == int(v) for v in vol_real)
                            else sum(vol_real)),
        "rows_unknown_flags": sum(1 for r in rows
                                  if r["flags"] & ~KNOWN_MASK),
        "flags_histogram": {str(k): v for k, v in sorted(
            Counter(r["flags"] for r in rows).items())},
        "distinct_time_msc": len({r["time_msc"] for r in rows}),
        "first_time": rows[0]["time"], "last_time": rows[-1]["time"],
        "first_time_msc": rows[0]["time_msc"],
        "last_time_msc": rows[-1]["time_msc"],
        "regressions": 0,
    }


def slice_window(rows, from_epoch, to_epoch):
    """Recorte [from,to) no epoch bruto; aquecimento e do chamador
    (incluir linhas anteriores no recorte). Sem reordenar."""
    if from_epoch is None and to_epoch is None:
        return rows
    out = [r for r in rows
           if (from_epoch is None or r["time"] >= from_epoch)
           and (to_epoch is None or r["time"] < to_epoch)]
    if not out:
        raise ValueError("recorte vazio")
    return out


def serialize(mini_rows, full_rows, *, mini_symbol, full_symbol,
              session_date, shift_seconds, hypothesis,
              mini_source_sha256=None, full_source_sha256=None,
              expected_pin=None):
    date.fromisoformat(session_date)          # valida a data
    if isinstance(shift_seconds, bool) or not isinstance(shift_seconds, int):
        raise ValueError("shift_seconds inteiro rotulado obrigatorio")
    if not hypothesis:
        raise ValueError("hypothesis (rotulo do relogio) obrigatoria")
    session_day = (date.fromisoformat(session_date)
                   - date(1970, 1, 1)).days
    merged = []
    for role_i, (role, symbol, rows) in enumerate(
            (("mini", mini_symbol, mini_rows),
             ("full", full_symbol, full_rows))):
        for i, line in enumerate(canonical_lines(role, symbol, rows)):
            r = rows[i]
            merged.append(((r["time_msc"], r["time"], role_i, i), line))
    merged.sort(key=lambda t: t[0])           # causal, estavel por simbolo
    body = [line for _, line in merged]
    stats = {"mini": role_stats(mini_rows), "full": role_stats(full_rows)}
    canon = {}
    for role, symbol, rows in (("mini", mini_symbol, mini_rows),
                               ("full", full_symbol, full_rows)):
        canon[role] = hashlib.sha256(
            ("\n".join(canonical_lines(role, symbol, rows)) + "\n")
            .encode()).hexdigest()
    meta = {"schema": SCHEMA, "version": VERSION, "label": LABEL,
            "session_date": session_date, "session_day": session_day,
            "shift_seconds": shift_seconds, "hypothesis": hypothesis,
            "mini_symbol": mini_symbol, "full_symbol": full_symbol,
            "merge_rule": "time_msc,time,role(mini<full),indice_original",
            "stats": stats, "canonical_rows_sha256": canon,
            "source_sha256": {"mini": mini_source_sha256,
                              "full": full_source_sha256}}
    pin = hashlib.sha256(json.dumps(meta, sort_keys=True).encode()).hexdigest()
    if expected_pin is not None and expected_pin != pin:
        raise ValueError("pin divergente: esperado %s obtido %s"
                         % (expected_pin, pin))
    meta["capture_pin"] = pin
    header = ["#%s" % SCHEMA,
              "#label=%s" % LABEL,
              "#session_date=%s" % session_date,
              "#session_day=%d" % session_day,
              "#shift_seconds=%d" % shift_seconds,
              "#hypothesis=%s" % hypothesis,
              "#mini_symbol=%s" % mini_symbol,
              "#full_symbol=%s" % full_symbol,
              "#mini_rows=%d" % stats["mini"]["rows"],
              "#full_rows=%d" % stats["full"]["rows"],
              "#mini_volume=%d" % stats["mini"]["volume_sum"],
              "#full_volume=%d" % stats["full"]["volume_sum"],
              "#capture_pin=%s" % pin,
              "role,symbol,time,time_msc,bid,ask,last,volume,"
              "volume_real,flags"]
    text = "\n".join(header + body) + "\n"
    meta["output_sha256"] = hashlib.sha256(text.encode()).hexdigest()
    meta["output_bytes"] = len(text.encode())
    return text, meta


def parse_capture_text(text):
    """Le de volta o arquivo serializado (verificacao independente)."""
    meta, rows = {}, {"mini": [], "full": []}
    for line in text.splitlines():
        if line.startswith("#"):
            if "=" in line:
                k, v = line[1:].split("=", 1)
                meta[k] = v
            continue
        if line.startswith("role,"):
            continue
        p = line.split(",")
        if len(p) != 10 or p[0] not in rows:
            raise ValueError("linha serializada invalida: %r" % line)
        rows[p[0]].append({"symbol": p[1], "time": int(p[2]),
                           "time_msc": int(p[3]), "bid": float(p[4]),
                           "ask": float(p[5]), "last": float(p[6]),
                           "volume": int(p[7]),
                           "volume_real": float(p[8]), "flags": int(p[9])})
    for role in rows:
        if not rows[role]:
            raise ValueError("sem linhas %s" % role)
        if int(meta[role + "_rows"]) != len(rows[role]):
            raise ValueError("contagem %s diverge do cabecalho" % role)
        if int(meta[role + "_volume"]) != sum(r["volume"]
                                              for r in rows[role]):
            raise ValueError("volume %s diverge do cabecalho" % role)
    return meta, rows


def compare_capture_quality(manifest, mql5_text):
    """Estatisticas do leitor MQL5 x manifesto: igualdade EXATA.

    Linhas esperadas (QF_CaptureReader.mqh FormatCaptureStats):
    capture,mini,rows,volume_sum,rows_unknown_flags,first_time_msc,
    last_time_msc,regressions,parse_errors   (idem full)
    """
    got = {}
    for line in mql5_text.strip().splitlines():
        p = line.strip().split(",")
        if len(p) != 9 or p[0] != "capture" or p[1] not in ("mini", "full"):
            raise ValueError("linha de qualidade invalida: %r" % line)
        got[p[1]] = [int(v) for v in p[2:]]
    if set(got) != {"mini", "full"}:
        raise ValueError("qualidade sem mini/full")
    divergent = []
    for role in ("mini", "full"):
        s = manifest["stats"][role]
        expected = [s["rows"], s["volume_sum"], s["rows_unknown_flags"],
                    s["first_time_msc"], s["last_time_msc"], 0, 0]
        if got[role] != expected:
            divergent.append({"role": role, "expected": expected,
                              "got": got[role]})
    return {"version": VERSION, "ok": not divergent,
            "label": LABEL, "divergent": divergent}


def _row(epoch, flags, last, qty):
    return {"time": epoch, "bid": last - .5, "ask": last + .5, "last": last,
            "volume": int(qty), "time_msc": epoch * 1000, "flags": flags,
            "volume_real": float(qty)}


def self_test():
    base = 1765876500                          # rotulo bruto fixture
    mini = [_row(base + 1, 1024 + 56, 5640.0, 300),
            _row(base + 1, 1024 + 56, 5640.0, 300),   # duplicata legitima
            _row(base + 2, 1280 + 88, 5640.5, 100)]   # unknown 0x500
    full = [_row(base + 1, 1024 + 56, 5640.0, 150)]
    text, meta = serialize(mini, full, mini_symbol="WDOF27",
                           full_symbol="DOLF27", session_date="2026-12-15",
                           shift_seconds=0, hypothesis="fixture_rotulo_bruto")
    assert meta["stats"]["mini"]["rows"] == 3
    assert meta["stats"]["mini"]["volume_sum"] == 700
    assert meta["stats"]["mini"]["rows_unknown_flags"] == 3
    assert meta["stats"]["mini"]["distinct_time_msc"] == 2
    assert meta["label"] == LABEL and len(meta["capture_pin"]) == 64
    head, rows = parse_capture_text(text)
    assert head["capture_pin"] == meta["capture_pin"]
    assert [r["volume"] for r in rows["mini"]] == [300, 300, 100]
    assert rows["mini"][2]["flags"] == 1280 + 88      # unknown preservado
    # Determinismo e pin fail-closed
    text2, meta2 = serialize(mini, full, mini_symbol="WDOF27",
                             full_symbol="DOLF27",
                             session_date="2026-12-15", shift_seconds=0,
                             hypothesis="fixture_rotulo_bruto",
                             expected_pin=meta["capture_pin"])
    assert text2 == text and meta2["output_sha256"] == meta["output_sha256"]
    for bad in (lambda: serialize(mini, full, mini_symbol="WDOF27",
                                  full_symbol="DOLF27",
                                  session_date="2026-12-15", shift_seconds=0,
                                  hypothesis="x", expected_pin="0" * 64),
                lambda: normalize([_row(base + 2, 56, 1.0, 1),
                                   _row(base + 1, 56, 1.0, 1)]),
                lambda: normalize([dict(_row(base, 56, 1.0, 1), extra=1)]),
                lambda: slice_window(mini, base + 99, None)):
        try:
            bad(); raise AssertionError("entrada invalida aceita")
        except ValueError:
            pass
    # Recorte [from,to) preserva ordem/multiplicidade
    assert len(slice_window(mini, base + 1, base + 2)) == 2
    # Comparador de qualidade exato
    q = ("capture,mini,3,700,3,%d,%d,0,0\n"
         "capture,full,1,150,1,%d,%d,0,0\n"
         % (mini[0]["time_msc"], mini[-1]["time_msc"],
            full[0]["time_msc"], full[0]["time_msc"]))
    assert compare_capture_quality(meta, q)["ok"]
    assert not compare_capture_quality(
        meta, q.replace(",700,", ",701,"))["ok"]
    print("qf_mt5_capture_serializer self-test 12/12 OK")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini")
    ap.add_argument("--full")
    ap.add_argument("--mini-symbol", default="WDOF27")
    ap.add_argument("--full-symbol", default="DOLF27")
    ap.add_argument("--session-date")
    ap.add_argument("--shift-seconds", type=int)
    ap.add_argument("--hypothesis")
    ap.add_argument("--from-epoch", type=int)
    ap.add_argument("--to-epoch", type=int)
    ap.add_argument("--expected-pin")
    ap.add_argument("--out")
    ap.add_argument("--manifest-out")
    ap.add_argument("--compare-quality", nargs=2,
                    metavar=("MANIFEST_JSON", "MQL5_QUALITY_CSV"))
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.compare_quality:
        with open(args.compare_quality[0]) as f:
            manifest = json.load(f)
        with open(args.compare_quality[1]) as f:
            report = compare_capture_quality(manifest, f.read())
        print(json.dumps(report, indent=2))
        return 0 if report["ok"] else 2
    if not (args.mini and args.full and args.session_date
            and args.shift_seconds is not None and args.hypothesis
            and args.out):
        ap.error("mini/full/session-date/shift/hypothesis/out obrigatorios")
    mini, mini_sha = load_capture(args.mini)
    full, full_sha = load_capture(args.full)
    mini = slice_window(mini, args.from_epoch, args.to_epoch)
    full = slice_window(full, args.from_epoch, args.to_epoch)
    text, meta = serialize(
        mini, full, mini_symbol=args.mini_symbol,
        full_symbol=args.full_symbol, session_date=args.session_date,
        shift_seconds=args.shift_seconds, hypothesis=args.hypothesis,
        mini_source_sha256=mini_sha, full_source_sha256=full_sha,
        expected_pin=args.expected_pin)
    with open(args.out, "w") as f:
        f.write(text)
    if args.manifest_out:
        with open(args.manifest_out, "w") as f:
            json.dump(meta, f, indent=2)
            f.write("\n")
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
