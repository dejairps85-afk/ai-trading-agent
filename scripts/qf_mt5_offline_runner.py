#!/usr/bin/env python3
"""Runner offline MT5 -> motor original QF016 (Chat 7721912673).

Ticks brutos (fixture rotulada ou registros reais auditados) sao
agregados em bins de 10s cheio/mini pela logica original de
profit_rf_pilot.scan (somente Buyer/Seller; lote grande qty>=lot,
mini=250/cheio=100; janela 09:15-14:00 America/Sao_Paulo), o vetor
vem de qf016_feature_adapter.feature_record (que importa
profit_rf_confidence.base/history originais, sem copia de formulas) e
a inferencia e qf016b_frozen_model.predict com modelo carregado UMA
vez. Latencias de ingestao/features/inferencia medidas com relogio
monotonico, p50/p95/p99 por etapa.

Semantica BUY/SELL do MT5 e indicacao do provedor NAO validada: sem
evidencia verificada e VINCULADA ao lote (asset/contratos/sessao/
janela + events_sha256 mini/full + sha256 do payload canonico da
evidencia, ver make_aggressor_evidence), toda decisao e ABSTAIN
antes de features/inferencia. integrity_gate do adaptador e chamado
para mini e full (cobertura exige a mesma evidencia); lado
desconhecido/conflitante bloqueia o bin e os bins de historico
k-10/k-20 que alimentam o vetor. Sessao unica: tick fora da data da
sessao (America/Sao_Paulo) e erro explicito, nunca agregado por
segundos do dia de outra data.

Book: as 27 features QF016 sao de tape (bins Buyer/Seller cheio/
mini) e o contrato original NAO exige book; este runner nao recebe
nem exige snapshots de book e nao bloqueia pesquisa de tape por
falta dele. Capacidades QuantumFlow que exigem book/OFI sao outra
trilha e continuam abstendo sem book validado.

A fixture declara semantica sintetica apenas para teste de
interface. Manifesto nao-fixture exige pins externos e
allow_fixture=False; pin nunca recalculado do proprio conteudo como
prova. Sem fit, sem PnL, sem superficie de ordem.
"""
import argparse
import csv
import hashlib
import json
import math
import re
import pathlib
import statistics
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import qf016b_frozen_model as frozen
import qf_mt5_readonly_adapter as mt5a
from qf016_feature_adapter import feature_record

SP = ZoneInfo("America/Sao_Paulo")
START, END = 9 * 3600 + 15 * 60, 14 * 3600  # profit_rf_pilot.START/END
LOT = {"mini": 250, "full": 100}
RUNNER_VERSION = "qf-mt5-offline-runner-v3"
_HEX64 = re.compile(r"[0-9a-f]{64}")
_EVIDENCE_FIELDS = ("source", "reference", "asset", "contract_mini",
                    "contract_full", "session", "window_from_msc",
                    "window_to_msc", "mini_events_sha256",
                    "full_events_sha256")


def _percentiles(samples_ms):
    if not samples_ms:
        return {"n": 0, "p50": None, "p95": None, "p99": None}
    s = sorted(samples_ms)
    def pct(q):
        i = min(len(s) - 1, math.ceil(q * len(s)) - 1)
        return s[max(0, i)]
    return {"n": len(s), "p50": pct(0.50), "p95": pct(0.95),
            "p99": pct(0.99), "mean": statistics.fmean(s)}


def evidence_payload_sha256(evidence):
    """SHA-256 do payload canonico da evidencia (sem o campo sha256)."""
    payload = {k: evidence.get(k) for k in _EVIDENCE_FIELDS}
    blob = json.dumps(payload, sort_keys=True,
                      separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()


def make_aggressor_evidence(*, source, reference, asset, contract_mini,
                            contract_full, session, window_from_msc,
                            window_to_msc, mini_ticks, full_ticks):
    """Evidencia de semantica BUY/SELL vinculada ao lote exato.

    O produtor (auditoria independente, ex. confronto COPY_TICKS_TRADE/
    ALL e B3/Profit) declara origem/referencia, asset, contratos,
    sessao e janela auditada; mini/full_events_sha256 amarram a
    evidencia aos ticks deste lote e sha256 amarra o payload inteiro.
    Qualquer troca de lote/ativo/janela invalida a evidencia.
    """
    ev = {"source": source, "reference": reference, "asset": asset,
          "contract_mini": contract_mini, "contract_full": contract_full,
          "session": session, "window_from_msc": window_from_msc,
          "window_to_msc": window_to_msc,
          "mini_events_sha256": mt5a.events_sha256(mini_ticks),
          "full_events_sha256": mt5a.events_sha256(full_ticks)}
    ev["sha256"] = evidence_payload_sha256(ev)
    return ev


def _evidence_reasons(evidence, *, asset, contract_mini, contract_full,
                      session, mini_ticks, full_ticks):
    """Motivos de rejeicao da evidencia; tupla vazia = vinculada e ok."""
    if not isinstance(evidence, dict):
        return ("evidencia_agressor_ausente",)
    reasons = []
    for k in ("source", "reference"):
        if not isinstance(evidence.get(k), str) or not evidence[k]:
            reasons.append(f"evidencia_sem_{k}")
    for k, want in (("asset", asset), ("contract_mini", contract_mini),
                    ("contract_full", contract_full),
                    ("session", session)):
        if evidence.get(k) != want:
            reasons.append(f"evidencia_{k}_divergente")
    wf, wt = evidence.get("window_from_msc"), evidence.get("window_to_msc")
    if type(wf) is not int or type(wt) is not int or not 0 < wf < wt:
        reasons.append("evidencia_janela_invalida")
    else:
        day = datetime.fromisoformat(session).replace(tzinfo=SP)
        lo = int(day.timestamp()) * 1000
        hi = int((day + timedelta(days=1)).timestamp()) * 1000
        if not lo <= wf < wt <= hi:
            reasons.append("evidencia_janela_fora_da_sessao")
    for k, ticks in (("mini_events_sha256", mini_ticks),
                     ("full_events_sha256", full_ticks)):
        if evidence.get(k) != mt5a.events_sha256(ticks):
            reasons.append(f"evidencia_{k}_divergente_do_lote")
    sha = evidence.get("sha256")
    if not isinstance(sha, str) or not _HEX64.fullmatch(sha):
        reasons.append("evidencia_sha256_invalido")
    elif sha != evidence_payload_sha256(evidence):
        reasons.append("evidencia_sha256_nao_confere_payload")
    return tuple(reasons)


def aggregate_bins(ticks, *, lot, session):
    """Ticks MT5 -> bins {k:[buy,sell,buy_large,sell_large]} (scan original).

    Sessao unica garantida: qualquer tick (negocio ou cotacao) fora da
    data da sessao em America/Sao_Paulo levanta ValueError. Somente
    negocios com agressor inequivoco entram nos bins; lado
    desconhecido/conflitante dentro da janela e registrado em
    diag["unknown_bins"] para bloquear o bin (e o historico dele),
    nunca descartado em silencio nem imputado.
    """
    if type(lot) is not int or lot <= 0:
        raise ValueError("lote_invalido")
    bins = {}
    diag = {"trades": 0, "quotes": 0, "unknown_side": 0,
            "outside_window": 0, "used": 0, "unknown_bins": set()}
    for t in ticks:
        local = datetime.fromtimestamp(t.time_msc / 1000, SP)
        if local.date().isoformat() != session:
            raise ValueError("sessao_nao_unica_tick_fora_da_data")
        if not t.is_trade:
            diag["quotes"] += 1
            continue
        diag["trades"] += 1
        clock = local.hour * 3600 + local.minute * 60 + local.second
        if not START <= clock < END:
            diag["outside_window"] += 1
            continue
        qty = t.volume_real
        if qty != int(qty) or qty <= 0:
            raise ValueError("volume_real_nao_inteiro_positivo")
        if t.aggressor is None:
            diag["unknown_side"] += 1
            diag["unknown_bins"].add(clock - clock % 10)
            continue
        qty = int(qty)
        a = bins.setdefault(clock - clock % 10, [0, 0, 0, 0])
        j = 0 if t.aggressor == "BUY" else 1
        a[j] += qty
        if qty >= lot:
            a[j + 2] += qty
        diag["used"] += 1
    diag["unknown_bins"] = tuple(sorted(diag["unknown_bins"]))
    return bins, diag


def _session_epoch_ms(session):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    dt = datetime.fromisoformat(session).replace(
        tzinfo=ZoneInfo("America/Sao_Paulo"))
    return int(dt.timestamp() * 1000)


def run_offline(*, mini_raw, full_raw, contract_mini, contract_full,
                asset, session, manifest, expected_sha256,
                expected_calendar_sha256, allow_fixture=False,
                aggressor_evidence=None, reference_bins=None,
                expected_evidence_sha256=None):
    """Executa ingestao->bins->feature_record->frozen.predict (1 carga).

    reference_bins=(full,mini) opcional: vetor de referencia
    independente comparado ao vetor do caminho MT5 (nunca o mesmo
    vetor como input dos dois lados).
    """
    if not allow_fixture and (not expected_sha256
                              or not expected_calendar_sha256):
        raise ValueError("pins_externos_obrigatorios")
    if not allow_fixture and not expected_evidence_sha256:
        raise ValueError("pin_externo_evidencia_ausente")
    t0 = time.perf_counter_ns()
    model = frozen.load_manifest(manifest, expected_sha256,
                                 expected_calendar_sha256,
                                 allow_fixture=allow_fixture)
    load_ms = (time.perf_counter_ns() - t0) / 1e6
    lat = {"ingestion": [], "features": [], "inference": []}

    t0 = time.perf_counter_ns()
    mini_ticks = mt5a.parse_events(mini_raw, symbol=contract_mini)
    full_ticks = mt5a.parse_events(full_raw, symbol=contract_full)
    mini_bins, mini_diag = aggregate_bins(mini_ticks, lot=LOT["mini"],
                                          session=session)
    full_bins, full_diag = aggregate_bins(full_ticks, lot=LOT["full"],
                                          session=session)
    lat["ingestion"].append((time.perf_counter_ns() - t0) / 1e6)

    # Evidencia vinculada ao lote + integrity_gate mini/full. Cobertura
    # do gate so e "comprovada" com a evidencia vinculada e janela
    # auditada dentro do span dos ticks; sem isso, BLOCK global.
    ev_reasons = _evidence_reasons(
        aggressor_evidence, asset=asset, contract_mini=contract_mini,
        contract_full=contract_full, session=session,
        mini_ticks=mini_ticks, full_ticks=full_ticks)
    # Pin externo: hash autocontido comprova vinculo, nao autoridade.
    # Uso nao-fixture exige pin independente da evidencia auditada.
    if not allow_fixture:
        if not isinstance(aggressor_evidence, dict) or \
                aggressor_evidence.get("sha256") != expected_evidence_sha256:
            ev_reasons = list(ev_reasons) + ["pin_externo_evidencia_divergente"]
    evidence_ok = not ev_reasons
    wf = aggressor_evidence.get("window_from_msc") if evidence_ok else None
    wt = aggressor_evidence.get("window_to_msc") if evidence_ok else None
    integrity, gates = {}, {}
    for name, ticks in (("mini", mini_ticks), ("full", full_ticks)):
        integrity[name] = mt5a.integrity_report(
            ticks, expected_from_msc=wf, expected_to_msc=wt,
            completeness_evidence=aggressor_evidence if evidence_ok
            else None)
        gates[name] = mt5a.integrity_gate(integrity[name])
    # Lado desconhecido/conflitante bloqueia o bin afetado (abaixo),
    # nao o lote inteiro; os demais motivos do gate bloqueiam tudo.
    per_bin_gate = {"agressor_incompleto", "agressor_conflitante"}
    global_reasons = list(ev_reasons)
    for name in ("mini", "full"):
        global_reasons += [f"gate_{name}:{r}" for r in gates[name]["reasons"]
                           if r not in per_bin_gate]
    unknown_bins = set(mini_diag["unknown_bins"]) | set(
        full_diag["unknown_bins"])

    decisions = []
    for k in sorted(mini_bins):
        if global_reasons:
            decisions.append({"bin_start": k, "decision": "ABSTAIN",
                              "reasons": tuple(global_reasons),
                              "vector": None, "probability": None})
            continue
        if wf is not None:
            # bin k e historico k-20..k+10 dentro da janela auditada
            day0 = _session_epoch_ms(session)
            if day0 + (k - 20) * 1000 < wf or day0 + k * 1000 > wt:
                decisions.append({
                    "bin_start": k, "decision": "ABSTAIN",
                    "reasons": ("bin_ou_historico_fora_janela_auditada",),
                    "vector": None, "probability": None})
                continue
        if unknown_bins & {k - 20, k - 10, k}:
            decisions.append({
                "bin_start": k, "decision": "ABSTAIN",
                "reasons": ("lado_desconhecido_no_bin_ou_historico",),
                "vector": None, "probability": None})
            continue
        t0 = time.perf_counter_ns()
        rec = feature_record(full_bins, mini_bins, k, asset=asset,
                             session=session,
                             contract_mini=contract_mini,
                             contract_full=contract_full)
        lat["features"].append((time.perf_counter_ns() - t0) / 1e6)
        if not rec.valid:
            decisions.append({"bin_start": k, "decision": "ABSTAIN",
                              "reasons": rec.reasons, "vector": None,
                              "probability": None})
            continue
        t0 = time.perf_counter_ns()
        pred = frozen.predict(model, rec)
        lat["inference"].append((time.perf_counter_ns() - t0) / 1e6)
        decisions.append({
            "bin_start": k, "decision": pred.decision,
            "reasons": getattr(pred, "reasons", ()),
            "predicted_net_brl": pred.predicted_net_brl,
            "probability": None,  # regressor: sem probabilidade
            "vector": list(rec.paired_features),
            "record_id": rec.record_id})
    comparison = None
    if reference_bins is not None:
        # Match exige n>0 vetores de 27 features completas comparados,
        # cobertura dos bins com vetor e decisao/markout originais
        # iguais; sem vetor comparado nunca e match.
        ref_full, ref_mini = reference_bins
        diffs, compared = [], []
        for d in decisions:
            if d["vector"] is None:
                continue
            k = d["bin_start"]
            if len(d["vector"]) != 27 or not all(
                    math.isfinite(v) for v in d["vector"]):
                diffs.append(f"{k}:vetor_mt5_incompleto")
                continue
            try:
                ref = feature_record(ref_full, ref_mini, k, asset=asset,
                                     session=session,
                                     contract_mini=contract_mini,
                                     contract_full=contract_full)
            except ValueError as exc:
                diffs.append(f"{k}:referencia_malformada:{exc}")
                continue
            if not ref.valid or ref.paired_features is None \
                    or len(ref.paired_features) != 27:
                diffs.append(f"{k}:referencia_invalida")
                continue
            compared.append(k)
            for i, (a, b) in enumerate(zip(d["vector"],
                                           ref.paired_features)):
                if not math.isclose(a, b, abs_tol=1e-12, rel_tol=1e-12):
                    diffs.append(f"{k}:feature_{i}")
            ref_pred = frozen.predict(model, ref)
            if ref_pred.decision != d["decision"]:
                diffs.append(f"{k}:decisao:{d['decision']}"
                             f"!={ref_pred.decision}")
            a, b = d.get("predicted_net_brl"), ref_pred.predicted_net_brl
            if (a is None) != (b is None) or (
                    a is not None and not math.isclose(
                        a, b, abs_tol=1e-12, rel_tol=1e-12)):
                diffs.append(f"{k}:markout:{a}!={b}")
        # Bins validos de referencia ausentes no caminho MT5 tambem
        # sao divergencia, nao so vetores emitidos.
        mt5_bins = {d["bin_start"] for d in decisions
                    if d["vector"] is not None}
        missing = []
        for k in sorted(ref_mini):
            if k in mt5_bins:
                continue
            try:
                ref = feature_record(ref_full, ref_mini, k, asset=asset,
                                     session=session,
                                     contract_mini=contract_mini,
                                     contract_full=contract_full)
            except ValueError:
                continue
            if ref.valid and ref.paired_features is not None and \
                    len(ref.paired_features) == 27:
                missing.append(k)
                diffs.append(f"{k}:bin_referencia_ausente_no_mt5")
        if not compared:
            diffs.append("sem_vetores_comparados")
        comparison = {"match": bool(compared) and not diffs,
                      "n_compared": len(compared),
                      "bins_compared": tuple(compared),
                      "reference_bins_missing_in_mt5": tuple(missing),
                      "features_per_vector": 27,
                      "diffs": tuple(diffs),
                      "reference": "bins_independentes_feature_record"
                                   "+frozen_predict_decisao_markout"}
    return {"runner_version": RUNNER_VERSION, "asset": asset,
            "session": session, "contract_mini": contract_mini,
            "contract_full": contract_full, "model_loads": 1,
            "model_id": model.model_id, "model_sha256": model.sha256
            if hasattr(model, "sha256") else None,
            "allow_fixture": allow_fixture,
            "aggressor_validated": evidence_ok,
            "evidence_reasons": ev_reasons,
            "integrity": integrity, "integrity_gate": gates,
            "book_required": False,
            "capability": "qf016_tape_features_sem_book",
            "n_mini_ticks": len(mini_ticks), "n_full_ticks": len(full_ticks),
            "mini_diag": mini_diag, "full_diag": full_diag,
            "decisions": decisions, "comparison": comparison,
            "latency_ms": {"model_load": load_ms,
                           **{s: _percentiles(v) for s, v in lat.items()}},
            "order": None, "executable": False, "order_permission": False}

def _read_ticks_csv(path):
    with open(path,newline='',encoding='utf-8-sig') as f:
        r=csv.DictReader(f,strict=True)
        req={'time','time_msc','bid','ask','last','volume','volume_real','flags'}
        if not r.fieldnames or len(r.fieldnames)!=len(set(r.fieldnames)) or not req<=set(r.fieldnames): raise ValueError('csv_cabecalho_invalido')
        rows=[]
        for row in r:
            if None in row or any(row[k] in (None,'') for k in req): raise ValueError('csv_linha_invalida')
            rows.append({k:(int(float(row[k])) if k in {'time','time_msc','flags'} else float(row[k])) for k in req})
    if not rows: raise ValueError('csv_vazio')
    return rows

def _load_json(path):
    with open(path,encoding='utf-8') as f: return json.load(f)

def main(argv=None):
    ap=argparse.ArgumentParser(description='Ingestao amostra real MT5 -> QF016 shadow, sem ordens')
    ap.add_argument('--mini-csv',required=True); ap.add_argument('--full-csv',required=True)
    ap.add_argument('--manifest',required=True); ap.add_argument('--evidence',required=True)
    ap.add_argument('--asset',choices=('WIN','WDO'),required=True); ap.add_argument('--session',required=True)
    ap.add_argument('--contract-mini',required=True); ap.add_argument('--contract-full',required=True)
    ap.add_argument('--expected-model-sha256',required=True); ap.add_argument('--expected-calendar-sha256',required=True); ap.add_argument('--expected-evidence-sha256',required=True)
    ap.add_argument('--output')
    a=ap.parse_args(argv)
    result=run_offline(mini_raw=_read_ticks_csv(a.mini_csv),full_raw=_read_ticks_csv(a.full_csv),contract_mini=a.contract_mini,contract_full=a.contract_full,asset=a.asset,session=a.session,manifest=_load_json(a.manifest),expected_sha256=a.expected_model_sha256,expected_calendar_sha256=a.expected_calendar_sha256,allow_fixture=False,aggressor_evidence=_load_json(a.evidence),expected_evidence_sha256=a.expected_evidence_sha256)
    # Saida agregada: sem vetores/dados brutos.
    out={k:v for k,v in result.items() if k not in {'decisions','integrity'}}
    out['decisions']=[{k:v for k,v in d.items() if k!='vector'} for d in result['decisions']]
    text=json.dumps(out,ensure_ascii=False,default=str,indent=2)
    if a.output:
        pathlib.Path(a.output).write_text(text+'\n',encoding='utf-8')
    else: print(text)
    return 0

def _fixture_ticks(session, spec):
    """spec: [(clock_s, aggressor, qty)] -> linhas copy_ticks rotuladas."""
    day = datetime.fromisoformat(session).replace(tzinfo=SP)
    rows = []
    for clock, side, qty in spec:
        epoch = int(day.timestamp()) + clock
        flags = mt5a.FLAG_LAST | mt5a.FLAG_VOLUME | (
            mt5a.FLAG_BUY if side == "BUY"
            else mt5a.FLAG_SELL if side == "SELL" else 0)
        rows.append({"time": epoch, "time_msc": epoch * 1000,
                     "bid": 170000.0, "ask": 170005.0, "last": 170000.0,
                     "volume": qty, "volume_real": float(qty),
                     "flags": flags})
    return rows


def _self_test():
    import unittest
    import qf016_parity_harness as parity

    session = "2026-12-11"
    k = 9 * 3600 + 20 * 60
    # Bins de referencia independentes (fixture do adapter original).
    ref_mini = {k - 20: [230, 170, 0, 0], k - 10: [460, 340, 250, 340],
                k: [800, 200, 800, 0]}
    ref_full = {k - 20: [3000, 1000, 3000, 1000],
                k: [6000, 2000, 6000, 2000]}
    # Ticks brutos que agregam exatamente nesses bins (lote grande
    # mini>=250, cheio>=100; parcelas menores nao contam como large).
    mini_spec = [(k - 20, "BUY", 200), (k - 20, "BUY", 30),
                 (k - 20, "SELL", 170),
                 (k - 10, "BUY", 250), (k - 10, "BUY", 210),
                 (k - 10, "SELL", 340),
                 (k, "BUY", 500), (k, "BUY", 300), (k, "SELL", 200)]
    full_spec = [(k - 20, "BUY", 1500), (k - 20, "BUY", 1500),
                 (k - 20, "SELL", 1000),
                 (k, "BUY", 3000), (k, "BUY", 3000),
                 (k, "SELL", 500), (k, "SELL", 1500)]
    manifest = parity.fixture_manifest()

    def evidence_for(mini_raw, full_raw):
        mini_t = mt5a.parse_events(mini_raw, symbol="WINZ26")
        full_t = mt5a.parse_events(full_raw, symbol="INDZ26")
        return make_aggressor_evidence(
            source="fixture_sintetica_rotulada",
            reference="semantica_declarada_teste_interface",
            asset="WIN", contract_mini="WINZ26", contract_full="INDZ26",
            session=session,
            window_from_msc=min(mini_t[0].time_msc, full_t[0].time_msc),
            window_to_msc=max(mini_t[-1].time_msc, full_t[-1].time_msc),
            mini_ticks=mini_t, full_ticks=full_t)

    evidence = evidence_for(_fixture_ticks(session, mini_spec),
                            _fixture_ticks(session, full_spec))

    def run(mini=None, full=None, ev=None, **kw):
        mini_raw = _fixture_ticks(session, mini or mini_spec)
        full_raw = _fixture_ticks(session, full or full_spec)
        return run_offline(
            mini_raw=mini_raw, full_raw=full_raw,
            contract_mini="WINZ26", contract_full="INDZ26", asset="WIN",
            session=session, manifest=manifest,
            expected_sha256=frozen.manifest_hash(manifest),
            expected_calendar_sha256=frozen.calendar_hash(
                manifest["trading_calendar"]),
            allow_fixture=True,
            aggressor_evidence=evidence if ev is None else ev,
            reference_bins=kw.pop('reference_bins', (ref_full, ref_mini)), **kw)

    class T(unittest.TestCase):
        def test_ticks_bins_vetor_referencia_decisao(self):
            r = run()
            self.assertTrue(r["comparison"]["match"], r["comparison"])
            self.assertEqual(r["comparison"]["n_compared"], 1)
            self.assertEqual(r["comparison"]["bins_compared"], (k,))
            self.assertEqual(r["integrity_gate"]["mini"]["verdict"], "PASS")
            self.assertEqual(r["integrity_gate"]["full"]["verdict"], "PASS")
            self.assertFalse(r["book_required"])
            bins, _ = aggregate_bins(
                mt5a.parse_events(_fixture_ticks(session, mini_spec),
                                  symbol="WINZ26"),
                lot=LOT["mini"], session=session)
            self.assertEqual(bins[k - 10], [460, 340, 250, 340])
            valid = [d for d in r["decisions"] if d["vector"]]
            self.assertEqual(len(valid), 1)
            self.assertEqual(len(valid[0]["vector"]), 27)
            self.assertIn(valid[0]["decision"], ("ACCEPT", "REJECT"))
            self.assertIsNone(valid[0]["probability"])
            self.assertEqual(r["model_loads"], 1)
            for stage in ("ingestion", "features", "inference"):
                self.assertIsNotNone(r["latency_ms"][stage]["p50"])
                self.assertIsNotNone(r["latency_ms"][stage]["p99"])
            print("latency_ms:", r["latency_ms"])
            print("decisions:", [(d["bin_start"], d["decision"])
                                  for d in r["decisions"]])

        def test_sem_evidencia_agressor_abstain(self):
            r = run_offline(
                mini_raw=_fixture_ticks(session, mini_spec),
                full_raw=_fixture_ticks(session, full_spec),
                contract_mini="WINZ26", contract_full="INDZ26",
                asset="WIN", session=session, manifest=manifest,
                expected_sha256=frozen.manifest_hash(manifest),
                expected_calendar_sha256=frozen.calendar_hash(
                    manifest["trading_calendar"]), allow_fixture=True)
            self.assertTrue(all(d["decision"] == "ABSTAIN"
                                and d["vector"] is None
                                for d in r["decisions"]))

        def test_manifesto_real_exige_pins(self):
            with self.assertRaises(ValueError):
                run_offline(
                    mini_raw=_fixture_ticks(session, mini_spec),
                    full_raw=_fixture_ticks(session, full_spec),
                    contract_mini="WINZ26", contract_full="INDZ26",
                    asset="WIN", session=session, manifest=manifest,
                    expected_sha256=None, expected_calendar_sha256=None,
                    allow_fixture=False, aggressor_evidence=evidence)

        def test_evidencia_nao_vinculada_abstain(self):
            # sha256 qualquer de 64 chars nao basta; troca de ativo,
            # sessao ou lote invalida a evidencia vinculada.
            for bad in (dict(evidence, sha256="0" * 64),
                        dict(evidence, asset="WDO"),
                        dict(evidence, session="2026-12-10"),
                        dict(evidence, mini_events_sha256="a" * 64),
                        {"source": "x", "reference": "y",
                         "sha256": "b" * 64}):
                r = run(ev=bad)
                self.assertFalse(r["aggressor_validated"], bad)
                self.assertTrue(r["evidence_reasons"])
                self.assertTrue(all(d["decision"] == "ABSTAIN"
                                    and d["vector"] is None
                                    for d in r["decisions"]))
                self.assertFalse(r["comparison"]["match"])
                self.assertEqual(r["comparison"]["n_compared"], 0)

        def test_sessao_unica(self):
            outro_dia = _fixture_ticks("2026-12-10", mini_spec[:1])
            with self.assertRaises(ValueError):
                run_offline(
                    mini_raw=_fixture_ticks(session, mini_spec) + outro_dia,
                    full_raw=_fixture_ticks(session, full_spec),
                    contract_mini="WINZ26", contract_full="INDZ26",
                    asset="WIN", session=session, manifest=manifest,
                    expected_sha256=frozen.manifest_hash(manifest),
                    expected_calendar_sha256=frozen.calendar_hash(
                        manifest["trading_calendar"]), allow_fixture=True,
                    aggressor_evidence=evidence)

        def test_lado_desconhecido_bloqueia_bin(self):
            spec = mini_spec + [(k, None, 100)]
            ev = evidence_for(_fixture_ticks(session, spec),
                              _fixture_ticks(session, full_spec))
            r = run(mini=spec, ev=ev)
            d = [x for x in r["decisions"] if x["bin_start"] == k][0]
            self.assertEqual(d["decision"], "ABSTAIN")
            self.assertIn("lado_desconhecido_no_bin_ou_historico",
                          d["reasons"])
            self.assertIsNone(d["vector"])
            self.assertEqual(r["mini_diag"]["unknown_bins"], (k,))
            self.assertFalse(r["comparison"]["match"])
            self.assertEqual(r["comparison"]["n_compared"], 0)

        def test_pin_externo_evidencia_nao_fixture(self):
            # allow_fixture=False sem pin externo: abstem mesmo com
            # hash autocontido valido.
            with self.assertRaisesRegex(
                    ValueError, "pin_externo_evidencia_ausente"):
                run_offline(
                    mini_raw=_fixture_ticks(session, mini_spec),
                    full_raw=_fixture_ticks(session, full_spec),
                    contract_mini="WINZ26", contract_full="INDZ26",
                    asset="WIN", session=session, manifest=manifest,
                    expected_sha256=frozen.manifest_hash(manifest),
                    expected_calendar_sha256=frozen.calendar_hash(
                        manifest["trading_calendar"]),
                    allow_fixture=False, aggressor_evidence=evidence)

        def test_bin_referencia_ausente_no_mt5(self):
            # Referencia valida em k+10 sem ticks MT5: divergencia.
            ref_m2 = dict(ref_mini); ref_m2[k + 10] = [800, 200, 800, 0]
            ref_f2 = dict(ref_full); ref_f2[k + 10] = [6000, 2000, 6000, 2000]
            r = run(reference_bins=(ref_f2, ref_m2))
            self.assertFalse(r["comparison"]["match"])
            self.assertIn(k + 10,
                          r["comparison"]["reference_bins_missing_in_mt5"])

        def test_no_order_surface(self):
            for name in ("order_send", "buy", "sell", "submit",
                         "execute", "fit"):
                self.assertNotIn(name, globals())

    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(T))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    import sys
    raise SystemExit(_self_test() if len(sys.argv)==1 else main())
