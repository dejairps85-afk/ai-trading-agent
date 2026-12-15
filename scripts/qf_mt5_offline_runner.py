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
evidencia de validacao (aggressor_evidence), toda decisao e ABSTAIN
antes de features/inferencia. A fixture declara semantica sintetica
apenas para teste de interface. Manifesto nao-fixture exige pins
externos e allow_fixture=False; pin nunca recalculado do proprio
conteudo como prova. Sem fit, sem PnL, sem superficie de ordem.
"""
import math
import statistics
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import qf016b_frozen_model as frozen
import qf_mt5_readonly_adapter as mt5a
from qf016_feature_adapter import feature_record

SP = ZoneInfo("America/Sao_Paulo")
START, END = 9 * 3600 + 15 * 60, 14 * 3600  # profit_rf_pilot.START/END
LOT = {"mini": 250, "full": 100}
RUNNER_VERSION = "qf-mt5-offline-runner-v1"


def _percentiles(samples_ms):
    if not samples_ms:
        return {"n": 0, "p50": None, "p95": None, "p99": None}
    s = sorted(samples_ms)
    def pct(q):
        i = min(len(s) - 1, math.ceil(q * len(s)) - 1)
        return s[max(0, i)]
    return {"n": len(s), "p50": pct(0.50), "p95": pct(0.95),
            "p99": pct(0.99), "mean": statistics.fmean(s)}


def aggregate_bins(ticks, *, lot):
    """Ticks MT5 -> bins {k:[buy,sell,buy_large,sell_large]} (scan original).

    Somente negocios com agressor inequivoco entram; cotacoes e lado
    desconhecido/conflitante sao contados e excluidos, nunca imputados.
    Relogio: epoch ms -> segundos do dia America/Sao_Paulo.
    """
    if type(lot) is not int or lot <= 0:
        raise ValueError("lote_invalido")
    bins, diag = {}, {"trades": 0, "quotes": 0, "unknown_side": 0,
                      "outside_window": 0, "used": 0}
    for t in ticks:
        if not t.is_trade:
            diag["quotes"] += 1
            continue
        diag["trades"] += 1
        if t.aggressor is None:
            diag["unknown_side"] += 1
            continue
        local = datetime.fromtimestamp(t.time_msc / 1000, SP)
        clock = local.hour * 3600 + local.minute * 60 + local.second
        if not START <= clock < END:
            diag["outside_window"] += 1
            continue
        qty = t.volume_real
        if qty != int(qty) or qty <= 0:
            raise ValueError("volume_real_nao_inteiro_positivo")
        qty = int(qty)
        a = bins.setdefault(clock - clock % 10, [0, 0, 0, 0])
        j = 0 if t.aggressor == "BUY" else 1
        a[j] += qty
        if qty >= lot:
            a[j + 2] += qty
        diag["used"] += 1
    return bins, diag


def run_offline(*, mini_raw, full_raw, contract_mini, contract_full,
                asset, session, manifest, expected_sha256,
                expected_calendar_sha256, allow_fixture=False,
                aggressor_evidence=None, reference_bins=None):
    """Executa ingestao->bins->feature_record->frozen.predict (1 carga).

    reference_bins=(full,mini) opcional: vetor de referencia
    independente comparado ao vetor do caminho MT5 (nunca o mesmo
    vetor como input dos dois lados).
    """
    if not allow_fixture and (not expected_sha256
                              or not expected_calendar_sha256):
        raise ValueError("pins_externos_obrigatorios")
    t0 = time.perf_counter_ns()
    model = frozen.load_manifest(manifest, expected_sha256,
                                 expected_calendar_sha256,
                                 allow_fixture=allow_fixture)
    load_ms = (time.perf_counter_ns() - t0) / 1e6
    lat = {"ingestion": [], "features": [], "inference": []}

    t0 = time.perf_counter_ns()
    mini_ticks = mt5a.parse_events(mini_raw, symbol=contract_mini)
    full_ticks = mt5a.parse_events(full_raw, symbol=contract_full)
    mini_bins, mini_diag = aggregate_bins(mini_ticks, lot=LOT["mini"])
    full_bins, full_diag = aggregate_bins(full_ticks, lot=LOT["full"])
    lat["ingestion"].append((time.perf_counter_ns() - t0) / 1e6)

    evidence_ok = isinstance(aggressor_evidence, dict) and all(
        isinstance(aggressor_evidence.get(k), str)
        and aggressor_evidence.get(k)
        for k in ("source", "reference", "sha256")) \
        and len(aggressor_evidence.get("sha256", "")) == 64
    decisions = []
    for k in sorted(mini_bins):
        if not evidence_ok:
            decisions.append({"bin_start": k, "decision": "ABSTAIN",
                              "reasons": ("agressor_mt5_nao_validado",),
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
        ref_full, ref_mini = reference_bins
        diffs = []
        for d in decisions:
            if d["vector"] is None:
                continue
            ref = feature_record(ref_full, ref_mini, d["bin_start"],
                                 asset=asset, session=session,
                                 contract_mini=contract_mini,
                                 contract_full=contract_full)
            if not ref.valid:
                diffs.append(f"{d['bin_start']}:referencia_invalida")
                continue
            for i, (a, b) in enumerate(zip(d["vector"],
                                           ref.paired_features)):
                if not math.isclose(a, b, abs_tol=1e-12, rel_tol=1e-12):
                    diffs.append(f"{d['bin_start']}:feature_{i}")
        comparison = {"match": not diffs, "diffs": tuple(diffs),
                      "reference": "bins_independentes_feature_record"}
    return {"runner_version": RUNNER_VERSION, "asset": asset,
            "session": session, "contract_mini": contract_mini,
            "contract_full": contract_full, "model_loads": 1,
            "model_id": model.model_id, "model_sha256": model.sha256
            if hasattr(model, "sha256") else None,
            "allow_fixture": allow_fixture,
            "aggressor_validated": evidence_ok,
            "n_mini_ticks": len(mini_ticks), "n_full_ticks": len(full_ticks),
            "mini_diag": mini_diag, "full_diag": full_diag,
            "decisions": decisions, "comparison": comparison,
            "latency_ms": {"model_load": load_ms,
                           **{s: _percentiles(v) for s, v in lat.items()}},
            "order": None, "executable": False, "order_permission": False}


def _fixture_ticks(session, spec):
    """spec: [(clock_s, aggressor, qty)] -> linhas copy_ticks rotuladas."""
    day = datetime.fromisoformat(session).replace(tzinfo=SP)
    rows = []
    for clock, side, qty in spec:
        epoch = int(day.timestamp()) + clock
        flags = mt5a.FLAG_LAST | mt5a.FLAG_VOLUME | (
            mt5a.FLAG_BUY if side == "BUY" else mt5a.FLAG_SELL)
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
    ref_mini = {k - 20: [230, 170, 0, 0], k - 10: [460, 340, 250, 0],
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
    evidence = {"source": "fixture_sintetica_rotulada",
                "reference": "semantica_declarada_teste_interface",
                "sha256": "0" * 64}

    def run(**kw):
        return run_offline(
            mini_raw=_fixture_ticks(session, mini_spec),
            full_raw=_fixture_ticks(session, full_spec),
            contract_mini="WINZ26", contract_full="INDZ26", asset="WIN",
            session=session, manifest=manifest,
            expected_sha256=frozen.manifest_hash(manifest),
            expected_calendar_sha256=frozen.calendar_hash(
                manifest["trading_calendar"]),
            allow_fixture=True, aggressor_evidence=evidence,
            reference_bins=(ref_full, ref_mini), **kw)

    class T(unittest.TestCase):
        def test_ticks_bins_vetor_referencia_decisao(self):
            r = run()
            self.assertTrue(r["comparison"]["match"], r["comparison"])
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

        def test_no_order_surface(self):
            for name in ("order_send", "buy", "sell", "submit",
                         "execute", "fit"):
                self.assertNotIn(name, globals())

    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(T))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_self_test())
