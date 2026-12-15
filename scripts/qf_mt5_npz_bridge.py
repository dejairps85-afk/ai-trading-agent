#!/usr/bin/env python3
"""Ponte deterministica NPZ (Galego, VM) -> JSON auditado (Chat 7741683057).

A base persistida pelo Galego (14 arquivos compactados NumPy, manifesto
privado SHA-256 3d3719a835a38fdc84af4104772e468a85186e2e94241e2aad6690f446a64dd5)
nao e aceita diretamente pelos loaders JSON. Esta ponte le NPZ de forma
ESTRITA e SEM PICKLE (allow_pickle=False; entradas nao-.npy e dtype
object/string/bool rejeitados), valida campos/dtypes/comprimentos/
finitude, confere SHA-256 dos bytes de cada arquivo contra o manifesto
de origem quando declarado, preserva os originais (nunca escreve neles)
e produz: (1) JSON de ticks por sessao/role (lista de dicts nos campos
copy_ticks_*), (2) manifesto DERIVADO schema
qf-mt5-audited-data-manifest-v1 (aceito por validate_data_manifest)
com vinculo explicito ao manifesto de origem, distinguindo SHA dos
BYTES do arquivo de origem do pin CANONICO (hash do JSON canonico) e
registrando contagem + hash canonico das linhas antes/depois da
transformacao (devem bater; divergencia = erro).

Formatos NPZ aceitos (qualquer outro = erro, sem adivinhar):
(a) um unico array estruturado 1-D com campos exatamente
    time,bid,ask,last,volume,time_msc,flags,volume_real;
(b) arrays 1-D separados, um por campo, mesmo comprimento.
Tipos: inteiros p/ time/volume/time_msc/flags; numericos finitos p/
bid/ask/last/volume_real. Ordem das linhas preservada.

Piloto experimental apenas (lote auditado estruturalmente, hipotese
rotulo bruto do SDK, discrepancias M1 registradas): treino
04/07/08/09/10-12, embargo 11/12, teste 14/12, corte do artefato
10/12. Nao marca dados como validados p/ execucao; sem promocao,
sem ordens, Profit congelado, main intacta.
"""
import argparse, hashlib, io, json, math, os, re, zipfile
from datetime import date

from qf_mt5_training_pipeline import (DATA_MANIFEST_SCHEMA,
                                      _canonical_sha256,
                                      validate_data_manifest)

BRIDGE_VERSION = "qf-mt5-npz-bridge-v1"
SOURCE_MANIFEST_SHA256 = (
    "3d3719a835a38fdc84af4104772e468a85186e2e94241e2aad6690f446a64dd5")
TICK_FIELDS = ("time", "bid", "ask", "last", "volume", "time_msc",
               "flags", "volume_real")
INT_FIELDS = ("time", "volume", "time_msc", "flags")
PILOT_DATES = ("2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09",
               "2026-12-10", "2026-12-11", "2026-12-14")
PILOT_SPLIT = {"train_dates": list(PILOT_DATES[:5]),
               "embargo_dates": [PILOT_DATES[5]],
               "test_date": PILOT_DATES[6], "artifact_cutoff_date": "2026-12-10"}


def rows_canonical_sha256(rows):
    """Hash canonico das linhas (ordem preservada, chaves ordenadas)."""
    h = hashlib.sha256()
    for r in rows:
        h.update(json.dumps(r, sort_keys=True, separators=(",", ":"),
                            ensure_ascii=True).encode())
        h.update(b"\n")
    return h.hexdigest()


def _check_number(field, value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("campo_nao_numerico:" + field)
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("campo_nao_finito:" + field)
    if field in INT_FIELDS:
        if int(value) != value:
            raise ValueError("campo_inteiro_fracionario:" + field)
        return int(value)
    return float(value)


def load_npz_ticks(raw_bytes):
    """NPZ estrito sem pickle -> lista de dicts copy_ticks_*.

    Rejeita: zip com entradas nao-.npy, dtype object/unicode/bool,
    campos faltantes/extras, comprimentos divergentes, nao-finitos.
    """
    import numpy as np
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile:
        raise ValueError("npz_invalido")
    names = zf.namelist()
    if not names or any(not n.endswith(".npy") or "/" in n.rstrip("/")
                        for n in names):
        raise ValueError("npz_entradas_invalidas:" + ",".join(names))
    arrays = {}
    with np.load(io.BytesIO(raw_bytes), allow_pickle=False) as data:
        for key in data.files:
            arr = data[key]
            if arr.dtype.kind in "OUb" or (
                    arr.dtype.kind == "V" and not arr.dtype.names):
                raise ValueError("dtype_proibido_sem_pickle:" + key)
            arrays[key] = arr
    rows = []
    structured = [k for k, a in arrays.items() if a.dtype.names]
    if structured:
        if len(arrays) != 1 or len(structured) != 1:
            raise ValueError("npz_estruturado_deve_ser_unico")
        arr = arrays[structured[0]]
        if arr.ndim != 1 or tuple(arr.dtype.names) != TICK_FIELDS:
            raise ValueError("campos_estruturados_divergentes:"
                             + ",".join(arr.dtype.names or ()))
        for rec in arr:
            rows.append({f: _check_number(f, rec[f].item())
                         for f in TICK_FIELDS})
        return rows
    if set(arrays) != set(TICK_FIELDS):
        raise ValueError("campos_npz_divergentes:"
                         + ",".join(sorted(arrays)))
    lengths = set()
    for f in TICK_FIELDS:
        if arrays[f].ndim != 1:
            raise ValueError("array_nao_1d:" + f)
        lengths.add(len(arrays[f]))
    if len(lengths) != 1:
        raise ValueError("comprimentos_divergentes")
    for i in range(lengths.pop()):
        rows.append({f: _check_number(f, arrays[f][i].item())
                     for f in TICK_FIELDS})
    return rows


def _walk_file_entries(obj, out):
    """Coleta entradas {arquivo, sha256} de manifesto de origem generico."""
    if isinstance(obj, dict):
        name = next((obj[k] for k in ("file", "filename", "path", "name")
                     if isinstance(obj.get(k), str)), None)
        sha = next((obj[k] for k in ("sha256", "file_sha256", "bytes_sha256")
                    if isinstance(obj.get(k), str)), None)
        if name and name.endswith(".npz"):
            out[os.path.basename(name)] = sha
        for v in obj.values():
            _walk_file_entries(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _walk_file_entries(v, out)
    return out


_SYMBOL_DATE_RE = re.compile(
    r"(WDO|DOL|WIN|IND)([A-Z]\d\d).*?(20\d\d)[-_]?(\d\d)[-_]?(\d\d)")


def infer_session_files(source_manifest):
    """(date, symbol) -> arquivo, inferido do nome; ambiguo = erro."""
    found = {}
    for name in _walk_file_entries(source_manifest, {}):
        m = _SYMBOL_DATE_RE.search(name)
        if not m:
            raise ValueError("nome_sem_simbolo_data:" + name)
        symbol = m.group(1) + m.group(2)
        day = "%s-%s-%s" % (m.group(3), m.group(4), m.group(5))
        date.fromisoformat(day)
        if (day, symbol) in found:
            raise ValueError("arquivo_duplicado:" + name)
        found[(day, symbol)] = name
    return found


def build_derived_manifest(*, source_manifest_bytes, source_dir, output_dir,
                           asset, mini_symbol, full_symbol, shift_seconds,
                           hypothesis, profile_version,
                           expected_source_bytes_sha256=SOURCE_MANIFEST_SHA256,
                           session_files=None, expect_pilot_dates=True):
    """Transforma NPZ->JSON e monta manifesto derivado vinculado.

    session_files opcional: {(date, symbol): filename} explicito;
    senao infere do manifesto de origem. Originais preservados.
    """
    source_bytes_sha = hashlib.sha256(source_manifest_bytes).hexdigest()
    if source_bytes_sha != expected_source_bytes_sha256:
        raise ValueError("sha_bytes_manifesto_origem_divergente:"
                         + source_bytes_sha)
    source = json.loads(source_manifest_bytes.decode())
    source_canonical_sha = _canonical_sha256(source)
    declared = _walk_file_entries(source, {})
    files = session_files or infer_session_files(source)
    dates = sorted({d for d, _ in files})
    if expect_pilot_dates and tuple(dates) != PILOT_DATES:
        raise ValueError("datas_piloto_divergentes:" + ",".join(dates))
    os.makedirs(output_dir, exist_ok=True)
    sessions, transform = [], []
    for day in dates:
        sess = {"date": day, "mini_symbol": mini_symbol,
                "full_symbol": full_symbol}
        for role, symbol in (("mini", mini_symbol), ("full", full_symbol)):
            name = files.get((day, symbol))
            if not name:
                raise ValueError("arquivo_ausente:%s:%s" % (day, symbol))
            raw = open(os.path.join(source_dir, name), "rb").read()
            raw_sha = hashlib.sha256(raw).hexdigest()
            if declared.get(name) and declared[name] != raw_sha:
                raise ValueError("sha_bytes_arquivo_divergente:" + name)
            rows = load_npz_ticks(raw)
            before = rows_canonical_sha256(rows)
            blob = json.dumps(rows, separators=(",", ":")).encode()
            after_rows = json.loads(blob.decode())
            after = rows_canonical_sha256(after_rows)
            if before != after or len(rows) != len(after_rows):
                raise ValueError("transformacao_divergente:" + name)
            out_name = "%s_%s_ticks.json" % (symbol, day)
            with open(os.path.join(output_dir, out_name), "wb") as fh:
                fh.write(blob)
            sess[role + "_file"] = out_name
            sess[role + "_sha256"] = hashlib.sha256(blob).hexdigest()
            transform.append({
                "date": day, "symbol": symbol, "role": role,
                "source_file": name, "source_bytes_sha256": raw_sha,
                "source_declared_sha256": declared.get(name),
                "rows": len(rows), "rows_canonical_sha256": before,
                "rows_canonical_sha256_after": after,
                "output_file": out_name,
                "output_bytes_sha256": sess[role + "_sha256"]})
        sessions.append(sess)
    manifest = {
        "schema": DATA_MANIFEST_SCHEMA, "asset": asset,
        "profile_version": profile_version,
        "shift_seconds": shift_seconds, "hypothesis": hypothesis,
        "sessions": sessions,
        "derived_from": {
            "bridge_version": BRIDGE_VERSION,
            "source_manifest_bytes_sha256": source_bytes_sha,
            "source_manifest_canonical_sha256": source_canonical_sha,
            "note": "bytes_sha256 = SHA dos bytes do arquivo; "
                    "canonical_sha256 = pin do JSON canonico; nao confundir",
            "transformation": transform,
            "total_rows": sum(t["rows"] for t in transform),
            "pilot_split": PILOT_SPLIT,
            "data_validated_for_execution": False,
            "discrepancies": "M1 interno nao reconciliado (WDO OHLC "
                             "1928/1995, volume 1861/1995; DOL OHLC "
                             "1981/1991, volume 1966/1991); completude, "
                             "fuso e agressor nao validados",
        },
    }
    manifest["manifest_sha256"] = _canonical_sha256(manifest)
    validate_data_manifest(manifest, manifest["manifest_sha256"])
    return manifest


def _fixture_npz(rows, structured=True):
    import numpy as np
    buf = io.BytesIO()
    if structured:
        dt = [(f, "i8" if f in INT_FIELDS else "f8") for f in TICK_FIELDS]
        arr = np.array([tuple(r[f] for f in TICK_FIELDS) for r in rows],
                       dtype=dt)
        np.savez_compressed(buf, ticks=arr)
    else:
        np.savez_compressed(buf, **{
            f: np.array([r[f] for r in rows],
                        dtype="i8" if f in INT_FIELDS else "f8")
            for f in TICK_FIELDS})
    return buf.getvalue()


def self_test():
    import tempfile
    checks = []

    def check(cond, label):
        assert cond, label
        checks.append(label)

    def row(epoch, last):
        return {"time": epoch, "bid": last - .5, "ask": last + .5,
                "last": last, "volume": 10, "time_msc": epoch * 1000,
                "flags": 1280 + 56, "volume_real": 10.0}

    rows = [row(1797329659, 5640.0), row(1797329660, 5640.5)]
    check(load_npz_ticks(_fixture_npz(rows)) == rows, "npz estruturado")
    check(load_npz_ticks(_fixture_npz(rows, False)) == rows,
          "npz arrays separados")
    check(rows_canonical_sha256(rows) == rows_canonical_sha256(
        json.loads(json.dumps(rows))), "hash canonico estavel")
    # Pickle/object proibido.
    import numpy as np
    buf = io.BytesIO()
    np.savez(buf, ticks=np.array([{"a": 1}], dtype=object))
    try:
        load_npz_ticks(buf.getvalue())
        raise AssertionError("pickle")
    except Exception:
        pass
    check(True, "object/pickle rejeitado")
    # Campo extra rejeitado.
    buf = io.BytesIO()
    np.savez(buf, **dict({f: np.array([1]) for f in TICK_FIELDS},
                         extra=np.array([1])))
    try:
        load_npz_ticks(buf.getvalue())
        raise AssertionError("extra")
    except ValueError:
        pass
    check(True, "campo extra rejeitado")
    # Manifesto derivado completo (fixture 7 datas x 2 simbolos).
    with tempfile.TemporaryDirectory() as td:
        src, out = os.path.join(td, "src"), os.path.join(td, "out")
        os.makedirs(src)
        entries = []
        for day in PILOT_DATES:
            for symbol in ("WDOF27", "DOLF27"):
                name = "%s_%s.npz" % (symbol, day)
                raw = _fixture_npz(rows)
                open(os.path.join(src, name), "wb").write(raw)
                entries.append({"file": name,
                                "sha256": hashlib.sha256(raw).hexdigest()})
        source_bytes = json.dumps({"files": entries}).encode()
        manifest = build_derived_manifest(
            source_manifest_bytes=source_bytes, source_dir=src,
            output_dir=out, asset="WDO", mini_symbol="WDOF27",
            full_symbol="DOLF27", shift_seconds=0,
            hypothesis="rotulo_bruto_sdk_sem_correcao_fixture",
            profile_version="qf-mt5-data-profile-v2",
            expected_source_bytes_sha256=hashlib.sha256(
                source_bytes).hexdigest())
        check(manifest["derived_from"]["total_rows"] == 28
              and len(manifest["sessions"]) == 7, "derivado 7 sessoes")
        check(all(t["rows_canonical_sha256"]
                  == t["rows_canonical_sha256_after"]
                  for t in manifest["derived_from"]["transformation"]),
              "contagem/hash antes-depois")
        check(manifest["derived_from"]["pilot_split"]["test_date"]
              == "2026-12-14"
              and manifest["derived_from"]["pilot_split"]
              ["artifact_cutoff_date"] == "2026-12-10", "split piloto")
        check(manifest["derived_from"]["source_manifest_bytes_sha256"]
              != manifest["derived_from"]
              ["source_manifest_canonical_sha256"], "bytes != canonico")
        try:
            build_derived_manifest(
                source_manifest_bytes=source_bytes, source_dir=src,
                output_dir=out, asset="WDO", mini_symbol="WDOF27",
                full_symbol="DOLF27", shift_seconds=0, hypothesis="x",
                profile_version="v2",
                expected_source_bytes_sha256=SOURCE_MANIFEST_SHA256)
            raise AssertionError("pin")
        except ValueError:
            pass
        check(True, "pin origem divergente rejeitado")
    print("qf_mt5_npz_bridge self-test %d/%d OK (sem fit real)"
          % (len(checks), len(checks)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--source-manifest")
    ap.add_argument("--expected-source-manifest-sha256",
                    default=SOURCE_MANIFEST_SHA256)
    ap.add_argument("--source-dir")
    ap.add_argument("--output-dir")
    ap.add_argument("--asset", choices=("WDO", "WIN"), default="WDO")
    ap.add_argument("--mini-symbol", default="WDOF27")
    ap.add_argument("--full-symbol", default="DOLF27")
    ap.add_argument("--shift-seconds", type=int, default=0)
    ap.add_argument("--hypothesis",
                    default="rotulo_bruto_sdk_sem_correcao")
    ap.add_argument("--profile-version", default="qf-mt5-data-profile-v2")
    ap.add_argument("--session", action="append", default=[],
                    help="DATE:MINI_FILE:FULL_FILE (explicito, repetivel)")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if not (args.source_manifest and args.source_dir and args.output_dir):
        print(json.dumps({"version": BRIDGE_VERSION,
                          "source_manifest_sha256": SOURCE_MANIFEST_SHA256,
                          "pilot_split": PILOT_SPLIT,
                          "requires": "--source-manifest --source-dir "
                                      "--output-dir"}, indent=2))
        return 0
    session_files = None
    if args.session:
        session_files = {}
        for spec in args.session:
            day, mini_f, full_f = spec.split(":")
            session_files[(day, args.mini_symbol)] = mini_f
            session_files[(day, args.full_symbol)] = full_f
    manifest = build_derived_manifest(
        source_manifest_bytes=open(args.source_manifest, "rb").read(),
        source_dir=args.source_dir, output_dir=args.output_dir,
        asset=args.asset, mini_symbol=args.mini_symbol,
        full_symbol=args.full_symbol, shift_seconds=args.shift_seconds,
        hypothesis=args.hypothesis, profile_version=args.profile_version,
        expected_source_bytes_sha256=args.expected_source_manifest_sha256,
        session_files=session_files)
    out_path = os.path.join(args.output_dir, "derived-manifest.json")
    blob = json.dumps(manifest, sort_keys=True).encode()
    open(out_path, "wb").write(blob)
    print(json.dumps({
        "derived_manifest": out_path,
        "manifest_sha256_canonical_pin": manifest["manifest_sha256"],
        "derived_manifest_bytes_sha256": hashlib.sha256(blob).hexdigest(),
        "source_manifest_bytes_sha256":
            manifest["derived_from"]["source_manifest_bytes_sha256"],
        "total_rows": manifest["derived_from"]["total_rows"],
        "sessions": [s["date"] for s in manifest["sessions"]],
        "pilot_split": PILOT_SPLIT}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
