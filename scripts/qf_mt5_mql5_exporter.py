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

VERSION = "qf-mt5-mql5-exporter-v1"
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


def parity_expected(manifest, vectors):
    """Probabilidades esperadas pelo loader Python original."""
    return [_predict(manifest, list(v)) for v in vectors]


def _decisions(schema, probs):
    out = {}
    for cut in FROZEN_CUTS:
        entry = {"p_ge_cut": sum(1 for p in probs if p >= cut)}
        if schema == "qf-mt5-observable-rf-v1":
            entry["p_le_1_minus_cut"] = sum(
                1 for p in probs if p <= 1.0 - cut)
        out["%.2f" % cut] = entry
    return out


def compare_parity(manifest, vectors, mql5_probs,
                   tolerance=DEFAULT_TOLERANCE):
    """Compara p/decisoes MQL5 x Python com tolerancia explicita."""
    if tolerance <= 0:
        raise ValueError("tolerancia_deve_ser_positiva")
    expected = parity_expected(manifest, vectors)
    if len(mql5_probs) != len(expected):
        raise ValueError("quantidade_vetores_divergente")
    diffs = [abs(a - b) for a, b in zip(expected, mql5_probs)]
    max_diff = max(diffs) if diffs else 0.0
    dec_py = _decisions(manifest["schema"], expected)
    dec_mq = _decisions(manifest["schema"], list(mql5_probs))
    return {"vectors": len(expected), "tolerance": tolerance,
            "max_abs_diff": max_diff,
            "within_tolerance": max_diff <= tolerance,
            "divergent_vectors": sum(1 for d in diffs if d > tolerance),
            "decisions_python": dec_py, "decisions_mql5": dec_mq,
            "decisions_equal": dec_py == dec_mq,
            "manifest_sha256": manifest["manifest_sha256"],
            "schema": manifest["schema"]}


def check_tester_diary(text):
    """Rejeita janela do Testador com substituicao de ticks reais."""
    low = (text or "").lower()
    hits = [m for m in GENERATED_TICK_MARKERS if m in low]
    return {"verdict": "rejected_generated_ticks" if hits else "no_marker",
            "markers_found": hits,
            "usable_for_flow_fills_profitability": not hits,
            "note": ("ticks gerados nao validam tape/fills/rentabilidade"
                     if hits else
                     "sem marcador; cobertura ainda exige verificacao")}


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
    check(clean["verdict"] == "no_marker", "diario_limpo_sem_marcador")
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
        return 2 if verdict["verdict"] != "no_marker" else 0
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
                parity["comparison"] = compare_parity(
                    manifest, vectors, json.load(fh),
                    tolerance=args.tolerance)
        if args.parity_out:
            with open(args.parity_out, "w", encoding="utf-8") as fh:
                json.dump(parity, fh, ensure_ascii=False)
        report["parity_vectors"] = len(vectors)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
