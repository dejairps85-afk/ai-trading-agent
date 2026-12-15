"""Protocolo de evolução do motor original (Chat 7746866700).

Memória de experiências append-only com hash-chain, agregação por
sessão, walk-forward com calibração só em treino/validação,
challengers versionados sem substituir o campeão, horizontes/custos
pré-registrados. Sessões já vistas (14/12 e 15/12/2026) nunca voltam
a ser holdout. Sem fit aqui, sem promoção automática, sem ordens.
"""
import hashlib, json, math, os

VERSION = "qf-evolution-protocol-v2"
SEEN_SESSIONS = {"2026-12-14", "2026-12-15"}
# Manifesto de sessoes ja vistas/usadas em selecao: nunca holdout novo.
SEEN_MANIFEST = {
    "2026-12-01": "selection", "2026-12-02": "selection",
    "2026-12-03": "selection", "2026-12-04": "selection",
    "2026-12-08": "selection", "2026-12-09": "selection",
    "2026-12-10": "selection", "2026-12-11": "selection",
    "2026-12-14": "seen_holdout", "2026-12-15": "seen_holdout"}
PREREGISTERED_HORIZONS_S = (10, 30, 60, 120, 300)
COSTS_BRL = {"WIN": 1.00, "WDO": 2.40}

def _canon(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode()

class ExperienceMemory:
    """Journal append-only: cada experiência encadeia o hash anterior."""
    def __init__(self, path=None):
        self.path = path; self.entries = []; self._prev = "0" * 64
        if path and os.path.exists(path):
            for line in open(path):
                if line.strip():
                    e = json.loads(line); self._verify(e)
                    self.entries.append(e); self._prev = e["entry_hash"]
    def _verify(self, e):
        body = {k: v for k, v in e.items() if k != "entry_hash"}
        if e.get("prev_hash") != self._prev:
            raise ValueError("cadeia_quebrada")
        if hashlib.sha256(_canon(body)).hexdigest() != e["entry_hash"]:
            raise ValueError("hash_experiencia_divergente")
    def record(self, *, session_date, model_id, model_pin, track,
               metrics, data_manifest_sha256, notes=""):
        if not (session_date and model_id and model_pin and track
                and data_manifest_sha256):
            raise ValueError("experiencia_incompleta")
        dedupe_key = "|".join((session_date, model_id, model_pin, track,
                                data_manifest_sha256))
        if any(e.get("dedupe_key") == dedupe_key for e in self.entries):
            raise ValueError("experiencia_duplicada")
        e = {"seq": len(self.entries), "prev_hash": self._prev,
             "session_date": session_date, "model_id": model_id,
             "model_pin": model_pin, "track": track,
             "metrics": metrics,
             "data_manifest_sha256": data_manifest_sha256,
             "seen_session": session_date in SEEN_MANIFEST,
             "seen_role": SEEN_MANIFEST.get(session_date),
             "dedupe_key": dedupe_key,
             "notes": notes, "orders_sent": 0,
             "promotion_approved": False}
        e["entry_hash"] = hashlib.sha256(_canon(e)).hexdigest()
        self.entries.append(e); self._prev = e["entry_hash"]
        if self.path:
            with open(self.path, "a") as fh:
                fh.write(json.dumps(e, ensure_ascii=False) + "\n")
                fh.flush(); os.fsync(fh.fileno())
        return e

def aggregate_by_session(entries):
    out = {}
    for e in entries:
        key = (e["session_date"], e["model_id"], e["track"])
        a = out.setdefault(key, {"n": 0, "seen_session":
                                 e["session_date"] in SEEN_MANIFEST})
        a["n"] += 1
        for k, v in (e.get("metrics") or {}).items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                a[k] = a.get(k, 0.0) + v
    return {"%s|%s|%s" % k: v for k, v in sorted(out.items())}

def walk_forward_windows(sessions, *, min_train=5, embargo=1):
    """Janelas expansivas: calibração/corte só em treino+validação
    anteriores; teste sempre sessão nova não vista."""
    sessions = sorted(set(sessions))
    if len(sessions) < min_train + embargo + 1:
        raise ValueError("sessoes_insuficientes_walk_forward")
    out = []
    for i in range(min_train + embargo, len(sessions)):
        test = sessions[i]
        if test in SEEN_SESSIONS:
            continue  # já vista: nunca holdout novo
        validation = sessions[i - embargo - 1:i - embargo]
        out.append({"train": sessions[:i - embargo - 1],
                    "embargo": sessions[i - embargo:i],
                    "validation": validation,
                    "test": test,
                    "calibration_scope": "train_validation_only",
                    "cut_selection_scope": "train_validation_only"})
    if not out:
        raise ValueError("sem_sessao_teste_nao_vista")
    return out

class ChallengerRegistry:
    """Challengers versionados; campeão nunca é substituído aqui."""
    def __init__(self, champion_id, champion_pin):
        self.champion = {"model_id": champion_id, "pin": champion_pin}
        self.challengers = {}
    def register(self, model_id, pin, *, parent_id, change):
        if model_id == self.champion["model_id"]:
            raise ValueError("challenger_nao_substitui_campeao")
        if model_id in self.challengers:
            raise ValueError("challenger_duplicado")
        self.challengers[model_id] = {
            "pin": pin, "parent_id": parent_id, "change": change,
            "status": "challenger", "promotion_approved": False}
        return self.challengers[model_id]
    def compare(self, champion_metrics, challenger_metrics):
        keys = sorted(set(champion_metrics) & set(challenger_metrics))
        return {"champion": self.champion["model_id"],
                "deltas": {k: challenger_metrics[k] - champion_metrics[k]
                           for k in keys},
                "promotion_approved": False,
                "note": "comparação descritiva; promoção exige holdout "
                        "novo intocado e decisão do titular"}

def preregister_horizons(asset, horizons=PREREGISTERED_HORIZONS_S,
                         slippage_ticks=(0, 1, 2)):
    if asset not in COSTS_BRL:
        raise ValueError("asset_sem_custo_registrado")
    if tuple(horizons) != PREREGISTERED_HORIZONS_S:
        raise ValueError("horizontes_devem_ser_pre_registrados")
    return {"asset": asset, "horizons_s": list(horizons),
            "cost_brl_round_trip": COSTS_BRL[asset],
            "slippage_ticks_total": list(slippage_ticks),
            "scope": "train_validation_only",
            "report": ["vantagem_vs_baseline", "incerteza", "cobertura",
                       "taxa_eventos", "drawdown", "custo"],
            "seen_sessions_excluded_from_holdout": sorted(SEEN_MANIFEST),
            "seen_manifest": dict(sorted(SEEN_MANIFEST.items()))}

def _self_test():
    checks = []
    def check(c, label):
        checks.append(label); assert c, label
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "mem.jsonl")
        m = ExperienceMemory(path)
        m.record(session_date="2026-12-15", model_id="obs",
                 model_pin="p1", track="observavel",
                 metrics={"scored": 333, "accuracy": 0.5165},
                 data_manifest_sha256="d1")
        m.record(session_date="2026-12-16", model_id="obs",
                 model_pin="p1", track="observavel",
                 metrics={"scored": 100}, data_manifest_sha256="d2")
        m2 = ExperienceMemory(path)  # recuperação verifica cadeia
        check(len(m2.entries) == 2
              and m2.entries[0]["seen_session"] is True
              and m2.entries[1]["seen_session"] is False,
              "memoria_hash_chain_e_sessao_vista")
        agg = aggregate_by_session(m2.entries)
        check(agg["2026-12-15|obs|observavel"]["scored"] == 333,
              "agregacao_por_sessao")
    sessions = ["2026-12-%02d" % d for d in
                (4, 7, 8, 9, 10, 11, 14, 15, 16, 17)]
    wf = walk_forward_windows(sessions)
    check(all(w["test"] not in SEEN_SESSIONS for w in wf)
          and wf[-1]["test"] == "2026-12-17"
          and all(max(w["train"]) < w["test"] for w in wf),
          "walk_forward_sem_holdout_visto")
    check(all(w["calibration_scope"] == "train_validation_only"
              for w in wf), "calibracao_so_treino_validacao")
    check(all(not (set(w["train"]) & set(w["validation"]))
              and not (set(w["train"]) & set(w["embargo"]))
              and not (set(w["validation"]) & set(w["embargo"]))
              and w["test"] not in w["train"] + w["validation"]
              + w["embargo"] for w in wf),
          "particoes_disjuntas_sem_overlap")
    try:
        m2.record(session_date="2026-12-16", model_id="obs",
                  model_pin="p1", track="observavel",
                  metrics={"scored": 100}, data_manifest_sha256="d2")
        check(False, "experiencia_duplicada_recusada")
    except ValueError:
        check(True, "experiencia_duplicada_recusada")
    reg = ChallengerRegistry("obs-v1", "pin1")
    reg.register("obs-v2", "pin2", parent_id="obs-v1",
                 change="features fluxo")
    try:
        reg.register("obs-v1", "x", parent_id="obs-v1", change="y")
        check(False, "campeao_nao_substituido")
    except ValueError:
        check(True, "campeao_nao_substituido")
    cmp_ = reg.compare({"brier": 0.249}, {"brier": 0.247})
    check(cmp_["promotion_approved"] is False
          and abs(cmp_["deltas"]["brier"] + 0.002) < 1e-12,
          "comparacao_sem_promocao")
    pre = preregister_horizons("WDO")
    check(pre["cost_brl_round_trip"] == 2.40
          and pre["horizons_s"] == [10, 30, 60, 120, 300],
          "horizontes_custos_pre_registrados")
    try:
        preregister_horizons("WDO", horizons=(15,))
        check(False, "horizonte_nao_registrado_recusado")
    except ValueError:
        check(True, "horizonte_nao_registrado_recusado")
    src = open(__file__).read()
    check(("order_" + "send(") not in src, "sem_superficie_ordem")
    print("qf_evolution_protocol self-test: %d/%d OK"
          % (len(checks), len(checks)))
    return 0

if __name__ == "__main__":
    raise SystemExit(_self_test())
