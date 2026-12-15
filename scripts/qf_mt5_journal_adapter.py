#!/usr/bin/env python3
"""Adaptador journal shadow MT5 -> experiencias/dataset MT5 proprio
(Chat 7752930826).

Integra o journal REAL do MT5 (qf_mt5_calibration_shadow v7:
header/prediction/abstention/ack prediction_persisted/outcome,
hash-chain verificada) ao ciclo de aprendizado continuo
(qf_horizon_trainer.ExperienceJournal), formando dataset MT5
PROPRIO -- nao aponta cache Profit e chama isso aprendizado MT5.

- Todas as decisoes entram, inclusive abstencoes e tardias
  (elegibilidade do ack; sem ack = unknown, inelegivel, nao apaga).
- Observavel 21 e 4 bracos QF008 com schema/versao/pin do modelo;
  vetor de features exigido para treinar (journal antigo so com
  hash e contado como sem_features, nao inventa vetor).
- Labels so de outcome posterior verificado no journal, por
  horizonte real 10/30/60/120/300s (entrada k+11, saida
  k+11+h); label de um horizonte nunca e replicado para outro;
  sem outcome daquele horizonte = pendente daquele horizonte.
- Idempotente: reexecutar nao duplica experiencia nem outcome.
- build_mt5_cache: eventos maduros deduplicados por contrato/
  sessao/k viram cache qf_mt5_event_cache_v1 + manifesto com
  contrato por sessao e pin SHA-256, para run_cycle com
  --cache-schema qf_mt5_event_cache_v1 (fonte MT5 separada).
Sem ordens, sem promocao, main/Profit/pesos intactos.
"""
import argparse, hashlib, json, math, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qf_horizon_trainer import (ARM_DIMS, HORIZONS, MT5_CACHE_SCHEMA,
                                ExperienceJournal, build_training_examples,
                                merge_examples, _canon, _finite, _sha_bytes)
from qf_mt5_calibration_shadow import (ShadowJournal, TARGET_OBSERVABLE,
                                       TARGET_QF008)

VERSION = "qf-mt5-journal-adapter-v3"
OBSERVABLE_SCHEMA = "qf-mt5-observable-rf-v1"
QF008_SCHEMA = "qf008-rf-classifier-v1"


def _arm_of(entry):
    if entry.get("arm"):
        return entry["arm"]
    if entry.get("schema") == OBSERVABLE_SCHEMA or \
            entry.get("target") == TARGET_OBSERVABLE:
        return "observable"
    return None


def adapt_shadow_journal(shadow_path, experience_path):
    """Le journal shadow verificado e anexa experiencias MT5.

    Retorna contadores: decisoes por tipo/elegibilidade, outcomes
    maturados, duplicatas (idempotencia), sem_features (journal
    pre-v7), pendentes sem outcome.
    """
    shadow = ShadowJournal(shadow_path)
    shadow.close()
    entries = shadow.entries
    header = entries[0] if entries and \
        entries[0].get("type") == "header" else None
    if header is None:
        raise ValueError("journal_shadow_sem_cabecalho")
    acks = {e["ref_seq"]: e for e in entries
            if e.get("type") == "prediction_persisted"}
    outcomes = {}
    for e in entries:
        if e.get("type") == "outcome":
            h = e.get("horizon_s") or 10
            outcomes.setdefault(e["key"], {}).setdefault(
                e["target"], {})[h] = e
    journal = ExperienceJournal(experience_path)
    counts = {"decisions": 0, "predictions": 0, "abstentions": 0,
              "eligible": 0, "late": 0, "unknown_eligibility": 0,
              "appended": 0, "duplicates": 0, "outcomes_matured": 0,
              "outcomes_duplicate": 0, "pending_no_outcome": 0,
              "without_features": 0, "without_arm": 0,
              "outcomes_by_horizon": {str(h): 0 for h in HORIZONS},
              "pending_by_horizon": {str(h): 0 for h in HORIZONS},
              "header_session": header.get("session_date"),
              "mini": header.get("mini"), "full": header.get("full"),
              "asset": header.get("asset"),
              "model_pins": header.get("model_pins")}
    for e in entries:
        if e.get("type") not in ("prediction", "abstention"):
            continue
        counts["decisions"] += 1
        counts["predictions" if e["type"] == "prediction"
               else "abstentions"] += 1
        ack = acks.get(e.get("seq"))
        eligible = ack.get("eligible") if ack else e.get("eligible")
        k = e.get("bin")
        if k is None and e.get("key"):
            _, _, kk = str(e["key"]).partition("|")
            k = int(kk) if kk.isdigit() else None
        if k is None:
            raise ValueError("decisao_sem_bin:" + str(e.get("key")))
        target_start = e.get("target_start_epoch")
        persisted = (ack or {}).get("persisted_at_epoch") or \
            e.get("persisted_at_epoch") or \
            e.get("inference_completed_at_epoch")
        if target_start is not None and _finite(persisted):
            t = k + 11 + (persisted - target_start)
        elif eligible is True:
            t = k + 10.5
        elif eligible is False:
            t = k + 12.0
        else:
            t = k + 12.0  # unknown: registrado inelegivel
        if eligible is True:
            counts["eligible"] += 1
            t = min(max(t, k + 10), k + 11)
        elif eligible is False:
            counts["late"] += 1
            t = max(t, k + 11 + 0.001)
        else:
            counts["unknown_eligibility"] += 1
        arm = _arm_of(e)
        if arm not in ARM_DIMS:
            counts["without_arm"] += 1
        features = e.get("features")
        if not isinstance(features, list):
            counts["without_features"] += 1
            features = None
        side = e.get("candidate_side")
        if arm == "observable":
            p = e.get("probability")
            implied = 1 if (_finite(p) and p >= 0.5) else -1
            cand_side = 1  # canonico; alvo = preco subiu
        else:
            implied = side if side in (1, -1) else 0
            cand_side = side
        rec = {"session_date": e.get("session")
               or header.get("session_date"),
               "asset": e.get("asset") or header.get("asset"),
               "contract": e.get("contract") or header.get("mini"),
               "full_contract": e.get("full") or header.get("full"),
               "k": k, "model_id": e.get("model"),
               "model_version": e.get("schema"),
               "model_pin": e.get("model_pin"),
               "source": "MT5", "schema": e.get("schema"),
               "arm": arm, "horizon_s": e.get("horizon_s") or 10,
               "predicted_at_session_sec": t,
               "p": e.get("probability"), "side": implied,
               "candidate_side": cand_side,
               "decision": e["type"],
               "reason": e.get("reason"),
               "features": features,
               "shadow_seq": e.get("seq"),
               "shadow_key": e.get("key"),
               "target": e.get("target"),
               "prospective": bool(e.get("prospective")),
               "logged_before_outcome":
                   (ack or {}).get("logged_before_outcome")}
        if rec["horizon_s"] not in HORIZONS:
            raise ValueError("horizonte_shadow_invalido")
        out = journal.append_prediction(rec)
        if out["appended"]:
            counts["appended"] += 1
        else:
            counts["duplicates"] += 1
        per_h = (outcomes.get(e.get("key"), {})
                 .get(e.get("target")) or {})
        if not per_h:
            counts["pending_no_outcome"] += 1
            for h in HORIZONS:
                counts["pending_by_horizon"][str(h)] += 1
            continue
        for h in HORIZONS:
            oc = per_h.get(h)
            if oc is None:
                counts["pending_by_horizon"][str(h)] += 1
                continue
            if h == rec["horizon_s"]:
                pid = out["prediction_id"]
            else:
                # experiencia por horizonte: mesma decisao/features,
                # label proprio daquele horizonte (nunca replicado)
                rec_h = dict(rec, horizon_s=h,
                             horizon_origin="outcome_real_por_horizonte")
                pid = journal.append_prediction(rec_h)["prediction_id"]
            deadline_epoch = e.get("target_deadline_epoch")
            attached = oc.get("attached_at_epoch")
            observed = k + 12 + h  # watermark fecha saida k+11+h
            if _finite(attached) and _finite(deadline_epoch):
                observed = max(observed, k + 22 + max(
                    0.0, attached - deadline_epoch))
            matured = journal.mature(
                pid, observed_at_session_sec=observed,
                entry_vwap=oc.get("entry_vwap"),
                exit_vwap=oc.get("exit_vwap"),
                missing=not (_finite(oc.get("entry_vwap"))
                             and _finite(oc.get("exit_vwap"))))
            if matured["appended"]:
                counts["outcomes_matured"] += 1
                counts["outcomes_by_horizon"][str(h)] += 1
            else:
                counts["outcomes_duplicate"] += 1
    counts["experience_journal_records"] = len(journal.records)
    counts["experience_journal_head_sha256"] = journal.prev
    counts["version"] = VERSION
    counts["orders_sent"] = 0
    counts["promotion_approved"] = False
    return counts


def build_mt5_cache(experience_path, asset, out_path,
                    manifest_path=None):
    """Dataset MT5 proprio: exemplos maduros deduplicados por
    contrato/sessao/k -> cache JSONL + manifesto pinado."""
    journal = ExperienceJournal(experience_path)
    built = build_training_examples(journal, asset, cache_source="MT5")
    empty = {"events": [], "sha256": "0" * 64, "asset": asset,
             "sessions": [], "coverage": {}, "source": "MT5",
             "schema": MT5_CACHE_SCHEMA, "contract": None,
             "contract_by_session": {}, "contract_unambiguous": True}
    merged, info = merge_examples(empty, built["examples"])
    events = sorted(merged["events"],
                    key=lambda e: (e["contract"], e["session_date"],
                                   e["k"]))
    for e in events:
        e.setdefault("source", "MT5")
    raw = "".join(json.dumps(e, sort_keys=True) + "\n" for e in events)
    blob = raw.encode("utf-8")
    with open(out_path, "wb") as fh:
        fh.write(blob); fh.flush(); os.fsync(fh.fileno())
    # pin sobre os bytes EFETIVAMENTE persistidos (Windows/CRLF:
    # open "w" gravaria CRLF e o hash pre-gravacao divergiria do
    # arquivo -- Galego 7753270990)
    persisted = open(out_path, "rb").read()
    assert persisted == blob, "cache_bytes_divergem_do_persistido"
    contract_by_session = {}
    for e in events:
        contract_by_session.setdefault(e["session_date"],
                                       e["contract"])
    manifest = {"schema": MT5_CACHE_SCHEMA, "source": "MT5",
                "asset": asset, "events": len(events),
                "sessions": sorted({e["session_date"] for e in events}),
                "contracts": sorted({e["contract"] for e in events}),
                "contract_by_session": contract_by_session,
                "cache_sha256": _sha_bytes(persisted),
                "cache_bytes": len(persisted),
                "dataset_sha256": built["dataset_sha256"],
                "journal_head_sha256": journal.prev,
                "groups": built["groups"], "rejected": built["rejected"],
                "duplicates_collapsed": built["duplicates_collapsed"],
                "merge": {k: v for k, v in info.items()
                          if not k.endswith("_seqs")},
                "base_cache_immutable": True,
                "bootstrap": ("usar --bootstrap no treinador no "
                              "primeiro fit; depois nao regenerar "
                              "esta base sem migracao auditada, so "
                              "incrementos do journal"),
                "orders_sent": 0, "promotion_approved": False,
                "version": VERSION}
    if manifest_path:
        with open(manifest_path, "wb") as fh:
            fh.write(json.dumps(manifest, indent=1,
                                sort_keys=True).encode("utf-8"))
    return manifest


def self_test():
    import tempfile
    checks = []

    def check(cond, name):
        checks.append(name)
        assert cond, name

    with tempfile.TemporaryDirectory() as td:
        sp = os.path.join(td, "shadow.jsonl")
        sj = ShadowJournal(sp)
        sj.ensure_header({"session_date": "2026-12-16",
                          "mini": "WDOF27", "full": "DOLF27",
                          "asset": "WDO", "hypothesis": "raw",
                          "shift_seconds": 0, "prospective": True,
                          "model_pins": {"obs": "pin-obs",
                                         "bits": "pin-bits"}})
        base_epoch = 1000000.0
        for i in range(3):
            k = 33300 + i * 100
            for model, schema, arm, target, feats, side in (
                    ("obs", OBSERVABLE_SCHEMA, "observable",
                     TARGET_OBSERVABLE, [0.5] + [0.0] * 20, None),
                    ("bits", QF008_SCHEMA, "mini_original",
                     TARGET_QF008, [0.5, 0, 0, 0], 1)):
                e = sj.append({
                    "type": "prediction", "model": model,
                    "key": f"2026-12-16|{k}", "session": "2026-12-16",
                    "bin": k, "asset": "WDO", "source": "MT5",
                    "arm": arm, "features": feats,
                    "contract": "WDOF27", "mini": "WDOF27",
                    "full": "DOLF27", "schema": schema,
                    "model_pin": "pin-" + model, "target": target,
                    "horizon_s": 10, "candidate_side": side,
                    "probability": 0.62,
                    "target_start_epoch": base_epoch + k + 11,
                    "target_deadline_epoch": base_epoch + k + 22,
                    "inference_completed_at_epoch": base_epoch + k + 10.5,
                    "prospective": True})
                sj.append({"type": "prediction_persisted",
                           "model": model, "key": e["key"],
                           "ref_seq": e["seq"], "ref_type": "prediction",
                           "persisted_at_epoch": base_epoch + k + 10.6,
                           "eligible": True,
                           "logged_before_outcome": True})
            for target in (TARGET_OBSERVABLE, TARGET_QF008):
                for hh in ((10, 30, 60) if i == 0 else (10,)):
                    sj.append({"type": "outcome",
                               "key": f"2026-12-16|{k}",
                               "session": "2026-12-16", "bin": k,
                               "asset": "WDO", "contract": "WDOF27",
                               "source": "MT5", "target": target,
                               "horizon_s": hh, "entry_vwap": 5640.0,
                               "exit_vwap": 5640.0 + hh / 10.0,
                               "entry_second": k + 11,
                               "exit_second": k + 11 + hh,
                               "candidate_side": 1,
                               "attached_at_epoch":
                                   base_epoch + k + 12 + hh})
                sj.append({"type": "outcome", "key": f"2026-12-16|{k}",
                           "session": "2026-12-16", "bin": k,
                           "asset": "WDO", "contract": "WDOF27",
                           "source": "MT5", "target": target,
                           "horizon_s": 10, "entry_vwap": 5640.0,
                           "exit_vwap": 5641.0, "entry_second": k + 11,
                           "exit_second": k + 21, "candidate_side": 1,
                           "attached_at_epoch": base_epoch + k + 23})
        # tardia + abstencao sem outcome: registradas, nao treinam
        k = 40000
        e = sj.append({"type": "abstention", "model": "obs",
                       "key": f"2026-12-16|{k}", "session": "2026-12-16",
                       "bin": k, "asset": "WDO", "source": "MT5",
                       "arm": "observable", "features": [0.0] * 21,
                       "contract": "WDOF27", "schema": OBSERVABLE_SCHEMA,
                       "model_pin": "pin-obs", "target": TARGET_OBSERVABLE,
                       "horizon_s": 10, "candidate_side": None,
                       "probability": None, "reason": "features_ausentes",
                       "target_start_epoch": base_epoch + k + 11,
                       "target_deadline_epoch": base_epoch + k + 22,
                       "prospective": True})
        sj.append({"type": "prediction_persisted", "model": "obs",
                   "key": e["key"], "ref_seq": e["seq"],
                   "ref_type": "abstention",
                   "persisted_at_epoch": base_epoch + k + 30,
                   "eligible": False, "logged_before_outcome": False})
        sj.close()
        ep = os.path.join(td, "experience.jsonl")
        r1 = adapt_shadow_journal(sp, ep)
        check(r1["decisions"] == 7 and r1["eligible"] == 6
              and r1["late"] == 1 and r1["outcomes_matured"] == 10
              and r1["outcomes_by_horizon"]["30"] == 2
              and r1["outcomes_by_horizon"]["60"] == 2
              and r1["outcomes_by_horizon"]["300"] == 0
              and r1["pending_by_horizon"]["300"] == 7
              and r1["pending_no_outcome"] == 1,
              "adaptador decisoes/elegibilidade/outcomes_por_horizonte")
        r2 = adapt_shadow_journal(sp, ep)
        check(r2["appended"] == 0 and r2["duplicates"] == 7
              and r2["outcomes_matured"] == 0,
              "adaptador idempotente")
        cache_path = os.path.join(td, "mt5cache.jsonl")
        man_path = os.path.join(td, "mt5cache.manifest.json")
        man = build_mt5_cache(ep, "WDO", cache_path, man_path)
        check(man["events"] == 3 and man["contracts"] == ["WDOF27"]
              and man["cache_sha256"]
              == _sha_bytes(open(cache_path, "rb").read())
              and b"\r" not in open(cache_path, "rb").read()
              and man["cache_bytes"]
              == len(open(cache_path, "rb").read()),
              "cache MT5 proprio deduplicado pinado bytes LF")
        from qf_horizon_trainer import load_cache
        loaded = load_cache(cache_path, man["cache_sha256"],
                            manifest_path=man_path,
                            schema=MT5_CACHE_SCHEMA)
        ev = loaded["events"][0]
        check(loaded["source"] == "MT5"
              and set(ev["features"]) == {"observable", "mini_original"}
              and "obs_entry_vwap" in ev["outcomes"]["10"]
              and "entry_vwap" in ev["outcomes"]["10"],
              "cache MT5 observavel+braco precos por alvo")
    print(f"qf_mt5_journal_adapter self-test {len(checks)}/{len(checks)} OK")
    for name in checks:
        print(" -", name)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--shadow-journal")
    ap.add_argument("--experience-journal")
    ap.add_argument("--asset", default="WDO")
    ap.add_argument("--mt5-cache-out")
    ap.add_argument("--mt5-cache-manifest")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.shadow_journal or not a.experience_journal:
        ap.error("--shadow-journal e --experience-journal obrigatorios")
    report = adapt_shadow_journal(a.shadow_journal,
                                  a.experience_journal)
    if a.mt5_cache_out:
        report["mt5_cache"] = build_mt5_cache(
            a.experience_journal, a.asset, a.mt5_cache_out,
            a.mt5_cache_manifest)
    print(json.dumps(report, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
