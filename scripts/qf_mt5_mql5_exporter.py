#!/usr/bin/env python3
"""Exportador MQL5 de modelos pinados + paridade (Chat 7748713259).

Converte artefatos congelados (observavel qf-mt5-observable-rf-v1 e
QF008 qf008-rf-classifier-v1) em include .mqh somente leitura para o
Testador do MT5, preservando ordem das features, cast float32 na
entrada, teste <=, fracao positiva da folha, media das arvores na
ordem, classes [0,1] e hash/pin do manifesto. Sem funcao de ordem,
sem retreino, sem converter o modelo em estrategia de indicadores.

Paridade: vetores de entrada -> probabilidades esperadas pelo loader
Python original (_predict); resultados vindos do MQL5 sao comparados
com tolerancia explicita (padrao 1e-12) e decisoes nos cortes
congelados 0.60/0.65/0.70/0.75 (QF008: so p>=corte, direcao = lado
candidato; observavel: ambas as direcoes). Divergencia acima da
tolerancia reprova.

Ticks gerados: diario do Testador com substituicao/geracao de ticks
(descarte de ticks reais, divergencia preco/volume) e REJEITADO para
validar fluxo/fills/rentabilidade -- a janela nao entra em nenhuma
metrica; vetores fixos em OnInit nao dependem do historico.
"""
import argparse
import hashlib
import json
import math
import re
import struct
import sys

from qf_mt5_calibration_shadow import _predict, load_pinned_model

VERSION = "qf-mt5-mql5-exporter-v2"
DEFAULT_TOLERANCE = 1e-12
FROZEN_CUTS = (0.60, 0.65, 0.70, 0.75)
GENERATED_TICK_MARKERS = (
    "ticks gerados", "generated ticks", "geracao de ticks",
    "geração de ticks", "tick generation", "descartou o dia",
    "discarded real ticks", "ticks reais descartados",
    "divergencias preco/volume", "divergências preço/volume",
    "price/volume divergence", "ticks com preco divergente",
    "ticks com preço divergente",
)


def _sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _ident(name):
    ident = re.sub(r"[^A-Za-z0-9_]", "_", str(name)).upper()
    if not ident or ident[0].isdigit():
        ident = "QF_" + ident
    return ident


def validate_model(manifest, expected_pin, allow_fixture=False):
    """Pin fail-closed + estrutura das arvores/classes."""
    load_pinned_model(manifest, expected_pin,
                      allow_fixture=allow_fixture)
    if list(manifest.get("classes") or []) != [0, 1]:
        raise ValueError("classes_devem_ser_0_1")
    n_feat = len(manifest["feature_names"])
    for tree in manifest["trees"]:
        nodes = tree.get("nodes") or []
        if not nodes:
            raise ValueError("arvore_sem_nos")
        for node in nodes:
            if "leaf_counts" in node:
                c = node["leaf_counts"]
                if len(c) != 2 or any(
                        isinstance(v, bool) or
                        not isinstance(v, (int, float)) or
                        not math.isfinite(v) or v < 0 for v in c) or \
                        c[0] + c[1] <= 0:
                    raise ValueError("leaf_counts_invalidos")
            else:
                if not (0 <= node["feature"] < n_feat):
                    raise ValueError("feature_index_fora_do_intervalo")
                if not math.isfinite(node["threshold"]):
                    raise ValueError("threshold_nao_finito")
                for side in ("left", "right"):
                    if not (0 <= node[side] < len(nodes)):
                        raise ValueError("filho_fora_do_intervalo")
    return manifest


def export_mqh(manifest, model_name):
    """Include MQL5 somente leitura; deterministico p/ mesmo modelo."""
    ident = _ident(model_name)
    names = manifest["feature_names"]
    lines = [
        "// Gerado por %s -- NAO editar a mao." % VERSION,
        "// Modelo pinado: schema=%s asset=%s arm=%s" % (
            manifest["schema"], manifest.get("asset"),
            manifest.get("arm")),
        "// manifest_sha256 (pin): %s" % manifest["manifest_sha256"],
        "// Somente leitura/testador: nenhuma funcao de ordem.",
        "#property strict",
        "",
        "struct QFNode_%s" % ident,
        "  {",
        "   int    feature;",
        "   double threshold;",
        "   int    left;",
        "   int    right;",
        "   double leaf0;",
        "   double leaf1;",
        "   bool   is_leaf;",
        "  };",
        "",
        "const string QF_%s_SCHEMA = \"%s\";" % (ident, manifest["schema"]),
        "const string QF_%s_ASSET = \"%s\";" % (
            ident, manifest.get("asset")),
        "const string QF_%s_MANIFEST_SHA256 = \"%s\";" % (
            ident, manifest["manifest_sha256"]),
        "const int QF_%s_CLASSES[2] = {0, 1};" % ident,
        "const int QF_%s_FEATURE_COUNT = %d;" % (ident, len(names)),
        "const string QF_%s_FEATURE_NAMES[%d] = {%s};" % (
            ident, len(names),
            ", ".join('"%s"' % n for n in names)),
        "const int QF_%s_TREE_COUNT = %d;" % (
            ident, len(manifest["trees"])),
    ]
    offsets, counts, node_rows = [], [], []
    for tree in manifest["trees"]:
        offsets.append(len(node_rows))
        counts.append(len(tree["nodes"]))
        for node in tree["nodes"]:
            if "leaf_counts" in node:
                c = node["leaf_counts"]
                node_rows.append("{-1, 0.0, -1, -1, %r, %r, true}"
                                 % (float(c[0]), float(c[1])))
            else:
                node_rows.append("{%d, %r, %d, %d, 0.0, 0.0, false}" % (
                    node["feature"], float(node["threshold"]),
                    node["left"], node["right"]))
    lines.append("const int QF_%s_TREE_OFFSET[%d] = {%s};" % (
        ident, len(offsets), ", ".join(str(o) for o in offsets)))
    lines.append("const int QF_%s_TREE_NODES[%d] = {%s};" % (
        ident, len(counts), ", ".join(str(c) for c in counts)))
    lines.append("const QFNode_%s QF_%s_NODES[%d] =" % (
        ident, ident, len(node_rows)))
    lines.append("  {")
    for i, row in enumerate(node_rows):
        lines.append("   %s%s" % (row, "," if i < len(node_rows) - 1
                                   else ""))
    lines += [
        "  };",
        "",
        "// Mesma semantica do loader Python: cast float32 na entrada,",
        "// teste <=, fracao positiva da folha, media na ordem.",
        "double QF_%s_Predict(const double &x[])" % ident,
        "  {",
        "   if(ArraySize(x) != QF_%s_FEATURE_COUNT) return -1.0;" % ident,
        "   double total1 = 0.0;",
        "   for(int t = 0; t < QF_%s_TREE_COUNT; t++)" % ident,
        "     {",
        "      int base = QF_%s_TREE_OFFSET[t];" % ident,
        "      int idx = 0;",
        "      while(!QF_%s_NODES[base + idx].is_leaf)" % ident,
        "        {",
        "         QFNode_%s node = QF_%s_NODES[base + idx];"
        % (ident, ident),
        "         float xv = (float)x[node.feature];",
        "         idx = (xv <= node.threshold) ? node.left : node.right;",
        "        }",
        "      QFNode_%s leaf = QF_%s_NODES[base + idx];"
        % (ident, ident),
        "      total1 += leaf.leaf1 / (leaf.leaf0 + leaf.leaf1);",
        "     }",
        "   return total1 / QF_%s_TREE_COUNT;" % ident,
        "  }",
        "",
    ]
    text = "\n".join(lines)
    return {"mqh": text, "mqh_sha256": _sha256_text(text),
            "model_name": model_name, "ident": ident,
            "manifest_sha256": manifest["manifest_sha256"],
            "schema": manifest["schema"],
            "feature_names": list(names), "classes": [0, 1],
            "tree_count": len(manifest["trees"]),
            "node_count": len(node_rows)}


def _validate_probs(probs, label):
    if not isinstance(probs, (list, tuple)) or not probs:
        raise ValueError("lote_vazio_" + label)
    for p in probs:
        if isinstance(p, bool) or not isinstance(p, (int, float)) \
                or not math.isfinite(p) or not 0.0 <= p <= 1.0:
            raise ValueError("probabilidade_invalida_" + label)
    return [float(p) for p in probs]


def _validate_vectors(vectors):
    if not isinstance(vectors, (list, tuple)) or not vectors:
        raise ValueError("lote_vazio_vetores")
    for v in vectors:
        if not isinstance(v, (list, tuple)) or not v:
            raise ValueError("vetor_vazio")
        for x in v:
            if isinstance(x, bool) or not isinstance(x, (int, float)) \
                    or not math.isfinite(x):
                raise ValueError("vetor_nao_finito")
    return [list(v) for v in vectors]


def parity_expected(manifest, vectors):
    """Probabilidades esperadas pelo loader Python original."""
    vectors = _validate_vectors(vectors)
    return _validate_probs(
        [_predict(manifest, list(v)) for v in vectors], "esperadas")


def _decisions(schema, probs):
    out = {}
    for cut in FROZEN_CUTS:
        entry = {"p_ge_cut": sum(1 for p in probs if p >= cut)}
        if schema == "qf-mt5-observable-rf-v1":
            entry["p_le_1_minus_cut"] = sum(
                1 for p in probs if p <= 1.0 - cut)
        out["%.2f" % cut] = entry
    return out


def _decision_label(schema, p, cut, side=None):
    """Decisao/lado de UM vetor (nunca total agregado)."""
    if schema == "qf-mt5-observable-rf-v1":
        if p >= cut:
            return "long"
        if p <= 1.0 - cut:
            return "short"
        return "none"
    # QF008: p = acerto do lado candidato; so p>=corte aceita,
    # direcao = lado candidato (p baixo NAO e entrada contraria)
    if p < cut:
        return "abstain"
    norm = {1: "buy", -1: "sell", "buy": "buy", "sell": "sell",
            "compra": "buy", "venda": "sell"}.get(side)
    return "accept_" + norm if norm else "accept_unknown_side"


def compare_parity(manifest, vectors, mql5_probs,
                   tolerance=DEFAULT_TOLERANCE, candidate_sides=None):
    """Compara p/decisoes MQL5 x Python com tolerancia explicita.

    Decisoes comparadas POR VETOR e lado (totais iguais com
    divergencias opostas NAO passam). Lote vazio, tolerancia nao
    finita e p nao finito/fora de [0,1] sao recusados antes de
    qualquer diferenca.
    """
    if isinstance(tolerance, bool) \
            or not isinstance(tolerance, (int, float)) \
            or not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("tolerancia_invalida")
    vectors = _validate_vectors(vectors)
    mql5_probs = _validate_probs(mql5_probs, "mql5")
    expected = parity_expected(manifest, vectors)
    if len(mql5_probs) != len(expected):
        raise ValueError("quantidade_vetores_divergente")
    if candidate_sides is not None \
            and len(candidate_sides) != len(expected):
        raise ValueError("quantidade_lados_divergente")
    sides = list(candidate_sides) if candidate_sides is not None \
        else [None] * len(expected)
    diffs = [abs(a - b) for a, b in zip(expected, mql5_probs)]
    max_diff = max(diffs)
    dec_py = _decisions(manifest["schema"], expected)
    dec_mq = _decisions(manifest["schema"], mql5_probs)
    per_cut = {}
    decisions_equal = True
    for cut in FROZEN_CUTS:
        mism = []
        for i, (a, b) in enumerate(zip(expected, mql5_probs)):
            la = _decision_label(manifest["schema"], a, cut, sides[i])
            lb = _decision_label(manifest["schema"], b, cut, sides[i])
            if la != lb:
                mism.append({"index": i, "python": la, "mql5": lb,
                             "side": sides[i]})
        per_cut["%.2f" % cut] = {
            "mismatch_count": len(mism), "mismatches": mism}
        if mism:
            decisions_equal = False
    return {"vectors": len(expected), "tolerance": tolerance,
            "max_abs_diff": max_diff,
            "within_tolerance": max_diff <= tolerance,
            "divergent_vectors": sum(1 for d in diffs if d > tolerance),
            "divergent_indices": [i for i, d in enumerate(diffs)
                                  if d > tolerance],
            "decisions_python": dec_py, "decisions_mql5": dec_mq,
            "decisions_per_vector": per_cut,
            "decisions_equal": decisions_equal,
            "manifest_sha256": manifest["manifest_sha256"],
            "schema": manifest["schema"]}


def check_tester_diary(text):
    """Rejeita janela do Testador com substituicao de ticks reais."""
    low = (text or "").lower()
    hits = [m for m in GENERATED_TICK_MARKERS if m in low]
    if hits:
        return {"verdict": "rejected_generated_ticks",
                "markers_found": hits,
                "usable_for_flow_fills_profitability": False,
                "coverage_verified": False,
                "note": "ticks gerados nao validam tape/fills/"
                        "rentabilidade"}
    # Ausencia de marcador (inclusive diario vazio) NAO autoriza
    # fluxo/fills/P&L: inconclusivo ate cobertura verificada.
    return {"verdict": "inconclusive_no_marker",
            "markers_found": [],
            "usable_for_flow_fills_profitability": False,
            "coverage_verified": False,
            "note": "sem marcador nao prova cobertura; verificar "
                    "cobertura/historico antes de usar"}


def _fixture(schema, arm=None):
    from qf_mt5_calibration_shadow import _fixture_model
    return _fixture_model(schema=schema, arm=arm)


def self_test():
    checks = []

    def check(cond, label):
        checks.append(label)
        assert cond, label

    obs = _fixture("qf-mt5-observable-rf-v1")
    validate_model(obs, obs["manifest_sha256"], allow_fixture=True)
    exp = export_mqh(obs, "observavel")
    check(obs["manifest_sha256"] in exp["mqh"], "pin_no_mqh")
    check(exp["feature_names"][0] in exp["mqh"]
          and "FEATURE_COUNT = 21" in exp["mqh"], "features_ordem")
    check("(float)x[node.feature]" in exp["mqh"]
          and "xv <= node.threshold" in exp["mqh"], "float32_le")
    check("order" not in exp["mqh"].lower().replace(
        "nenhuma funcao de ordem", ""), "sem_superficie_ordem")
    check(export_mqh(obs, "observavel")["mqh_sha256"]
          == exp["mqh_sha256"], "export_deterministico")
    try:
        validate_model(obs, "0" * 64, allow_fixture=True)
        check(False, "pin_divergente_recusado")
    except ValueError:
        check(True, "pin_divergente_recusado")
    bad = dict(obs, classes=[1, 0])
    from qf_mt5_calibration_shadow import _canonical_sha256
    bad["manifest_sha256"] = _canonical_sha256(
        {k: v for k, v in bad.items() if k != "manifest_sha256"})
    try:
        validate_model(bad, bad["manifest_sha256"], allow_fixture=True)
        check(False, "classes_invertidas_recusadas")
    except ValueError:
        check(True, "classes_invertidas_recusadas")
    vecs = [[0.0] * 21, [1.0] + [0.0] * 20,
            [0.5] + [0.0] * 20]
    expected = parity_expected(obs, vecs)
    check(expected == [0.8, 0.2, 0.8], "paridade_esperada_conhecida")
    ok = compare_parity(obs, vecs, list(expected))
    check(ok["within_tolerance"] and ok["decisions_equal"]
          and ok["max_abs_diff"] == 0.0, "paridade_ok")
    off = compare_parity(obs, vecs,
                         [expected[0] + 1e-9] + expected[1:])
    check(not off["within_tolerance"]
          and off["divergent_vectors"] == 1, "divergencia_detectada")
    bits = _fixture("qf008-rf-classifier-v1", arm="paired_extended")
    validate_model(bits, bits["manifest_sha256"], allow_fixture=True)
    expb = export_mqh(bits, "pareado_estendido")
    check("FEATURE_COUNT = 27" in expb["mqh"], "qf008_27_features")
    dec = _decisions(bits["schema"], [0.1, 0.9])
    check(dec["0.60"] == {"p_ge_cut": 1}, "qf008_so_p_ge_corte")
    diary = check_tester_diary(
        "descarte do dia inteiro de ticks reais e uso de geracao "
        "de ticks; divergencias preco/volume em 563 barras")
    check(diary["verdict"] == "rejected_generated_ticks"
          and not diary["usable_for_flow_fills_profitability"],
          "ticks_gerados_rejeitados")
    clean = check_tester_diary("Cada tick e baseado em um tick real")
    check(clean["verdict"] == "inconclusive_no_marker"
          and not clean["usable_for_flow_fills_profitability"],
          "diario_sem_marcador_inconclusivo")
    empty_diary = check_tester_diary("")
    check(empty_diary["verdict"] == "inconclusive_no_marker"
          and not empty_diary["usable_for_flow_fills_profitability"],
          "diario_vazio_inconclusivo")
    # decisoes por vetor: totais iguais, divergencias opostas
    swap = compare_parity(obs, vecs[:2], [expected[1], expected[0]])
    check(swap["decisions_python"] == swap["decisions_mql5"]
          and not swap["decisions_equal"]
          and swap["decisions_per_vector"]["0.60"]["mismatch_count"] == 2,
          "decisoes_por_vetor_nao_totais")
    bits_vecs = [[0.0] * 27, [0.0] * 27]
    bits_exp = parity_expected(bits, bits_vecs)
    sided = compare_parity(bits, bits_vecs, list(bits_exp),
                           candidate_sides=["buy", "sell"])
    check(sided["decisions_equal"], "qf008_lado_por_vetor_ok")
    for bad_call, label in (
            (lambda: compare_parity(obs, [], []), "lote_vazio_recusado"),
            (lambda: compare_parity(obs, vecs, []),
             "lote_mql5_vazio_recusado"),
            (lambda: compare_parity(obs, vecs, list(expected),
                                    tolerance=float("nan")),
             "tolerancia_nan_recusada"),
            (lambda: compare_parity(obs, vecs, list(expected),
                                    tolerance=float("inf")),
             "tolerancia_inf_recusada"),
            (lambda: compare_parity(
                obs, vecs, [float("nan")] + expected[1:]),
             "p_nan_recusada"),
            (lambda: compare_parity(
                obs, vecs, [1.5] + expected[1:]),
             "p_fora_intervalo_recusada"),
            (lambda: compare_parity(
                obs, vecs, [-0.1] + expected[1:]),
             "p_negativa_recusada")):
        try:
            bad_call()
            check(False, label)
        except ValueError:
            check(True, label)
    # float32: valor logo acima do threshold em float64 que arredonda
    # para o threshold em float32 segue o ramo <= (loader original)
    v = struct.unpack("f", struct.pack("f", 0.5))[0]
    check(parity_expected(obs, [[v + 1e-9] + [0.0] * 20]) == [0.8],
          "float32_fronteira")
    print("qf_mt5_mql5_exporter self-test %d/%d OK"
          % (len(checks), len(checks)))
    return checks


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--model-json")
    ap.add_argument("--pin")
    ap.add_argument("--name", default="modelo")
    ap.add_argument("--out-mqh")
    ap.add_argument("--vectors-json",
                    help="lista JSON de vetores na ordem das features")
    ap.add_argument("--parity-out")
    ap.add_argument("--mql5-probs-json",
                    help="lista JSON de p vindos do MQL5 p/ comparar")
    ap.add_argument("--sides-json",
                    help="lista JSON de lados candidatos por vetor")
    ap.add_argument("--tolerance", type=float,
                    default=DEFAULT_TOLERANCE)
    ap.add_argument("--check-diary",
                    help="arquivo de diario do Testador a verificar")
    ap.add_argument("--allow-fixture", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        self_test()
        return 0
    if args.check_diary:
        with open(args.check_diary, encoding="utf-8",
                  errors="replace") as fh:
            verdict = check_tester_diary(fh.read())
        print(json.dumps(verdict, ensure_ascii=False, indent=2))
        return 0 if verdict["usable_for_flow_fills_profitability"] else 2
    if not args.model_json or not args.pin:
        ap.error("--model-json e --pin obrigatorios")
    with open(args.model_json, encoding="utf-8") as fh:
        manifest = json.load(fh)
    validate_model(manifest, args.pin, allow_fixture=args.allow_fixture)
    exp = export_mqh(manifest, args.name)
    if args.out_mqh:
        with open(args.out_mqh, "w", encoding="utf-8") as fh:
            fh.write(exp["mqh"])
    report = {k: v for k, v in exp.items() if k != "mqh"}
    if args.vectors_json:
        with open(args.vectors_json, encoding="utf-8") as fh:
            vectors = json.load(fh)
        expected = parity_expected(manifest, vectors)
        parity = {"vectors": len(vectors),
                  "tolerance": args.tolerance,
                  "expected_probs": expected,
                  "vectors_sha256": _sha256_text(json.dumps(
                      vectors, separators=(",", ":"))),
                  "manifest_sha256": manifest["manifest_sha256"],
                  "feature_names": manifest["feature_names"],
                  "classes": [0, 1]}
        if args.mql5_probs_json:
            with open(args.mql5_probs_json, encoding="utf-8") as fh:
                sides = None
                if args.sides_json:
                    with open(args.sides_json, encoding="utf-8") as sf:
                        sides = json.load(sf)
                parity["comparison"] = compare_parity(
                    manifest, vectors, json.load(fh),
                    tolerance=args.tolerance, candidate_sides=sides)
        if args.parity_out:
            with open(args.parity_out, "w", encoding="utf-8") as fh:
                json.dump(parity, fh, ensure_ascii=False)
        report["parity_vectors"] = len(vectors)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
