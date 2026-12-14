#!/usr/bin/env python3
"""Mapa adaptador motor original -> Profit, SOMENTE sinal (sem ordens).

Fluxo mapeado (nenhuma etapa envia ordem, plano de gate ou automacao):

  profit_rf_pilot.scan(entry, day, symbol, tick, lot)
      bins 10s cheio(100)/mini(250) + precos, manifesto autorizado
  profit_rf_confidence.base/history
      features originais (via qf016_feature_adapter, sem copia)
  qf016_feature_adapter.feature_record(...)
      FeatureRecord causal 14/27, valid=False = abstinencia
  qf016b_frozen_model.predict(model, record)
      Ridge/RF congelado; saida = markout proxy, NAO fill
  signal_envelope(model, record)  <-- este modulo
      envelope versionado p/ observacao: decisao, lado, plot Profit
  Profit NTSL observador (Plot/Plot2...), conta Simulador/Replay
      QF_Renko_Temporal_Research.ntsl e baseline F0 SEPARADO, nao e a IA;
      HabilitarSimulador/AceitarAgressaoNativa permanecem False aqui.

Fronteiras fail-closed: ACCEPT nao vira BuyAtMarket/SellShortAtMarket,
nao gera TradePlan (markout proxy nao e preco executavel) e
order_permission/executable sao sempre False. Integracao executavel
exigiria, fora daqui: preco contemporaneo observado, paper gate,
conta simuladora verificada e autorizacao nova.
"""
from dataclasses import dataclass

from qf016b_frozen_model import predict

ADAPTER_MAP_VERSION = "qf-profit-signal-adapter-v1"
ENGINE_MAP = (
    ("profit_rf_pilot.scan", "bins_10s_full_mini"),
    ("profit_rf_confidence.base/history", "features_originais"),
    ("qf016_feature_adapter.feature_record", "FeatureRecord_14_27"),
    ("qf016b_frozen_model.predict", "decisao_markout_proxy"),
    ("qf_profit_signal_adapter.signal_envelope", "envelope_observacao"),
    ("Profit NTSL Plot (Simulador/Replay)", "visualizacao_sem_ordem"),
)
_ASSET_PREFIX = {"WIN": ("WIN", "IND"), "WDO": ("WDO", "DOL")}


@dataclass(frozen=True)
class SignalEnvelope:
    adapter_version: str
    decision: str            # ACCEPT | REJECT | ABSTAIN (frozen)
    reasons: tuple
    asset: str
    contract_mini: str
    contract_full: str
    session: str
    decision_at: int         # segundos do dia SP (k+11 do adaptador)
    side: int                # lado candidato +1/-1; 0 sem lado
    profit_plot_value: int   # side se ACCEPT, senao 0 (so Plot)
    predicted_net_brl: float  # markout proxy; None em abstinencia
    model_id: str
    model_sha256: str
    record_id: str
    executable: bool = False
    order_permission: bool = False


def signal_envelope(model, record):
    """FeatureRecord + modelo congelado -> envelope de observacao.

    Nao constroi plano, nao chama gate/broker/Profit e nao tem
    superficie de ordem: o unico destino mapeado e Plot no simulador.
    """
    asset = getattr(record, "asset", None)
    mini = getattr(record, "contract_mini", None)
    full = getattr(record, "contract_full", None)
    if asset not in _ASSET_PREFIX or not isinstance(mini, str) \
            or not isinstance(full, str) \
            or not mini.startswith(_ASSET_PREFIX[asset][0]) \
            or not full.startswith(_ASSET_PREFIX[asset][1]) \
            or mini[3:] != full[3:]:
        raise ValueError("contrato_cheio_mini_divergente")
    decision_at = getattr(record, "decision_at", None)
    if type(decision_at) is not int or not 0 <= decision_at < 86400:
        raise ValueError("decision_at_invalido")
    pred = predict(model, record)
    side = getattr(record, "side", 0)
    if type(side) is not int or side not in (1, -1, 0):
        raise ValueError("lado_invalido")
    return SignalEnvelope(
        adapter_version=ADAPTER_MAP_VERSION, decision=pred.decision,
        reasons=pred.reasons, asset=asset, contract_mini=mini,
        contract_full=full, session=getattr(record, "session", None),
        decision_at=decision_at, side=side,
        profit_plot_value=side if pred.decision == "ACCEPT" else 0,
        predicted_net_brl=pred.predicted_net_brl,
        model_id=pred.model_id, model_sha256=pred.model_sha256,
        record_id=pred.record_id)


def _self_test():
    import unittest
    from types import SimpleNamespace

    from qf016b_frozen_model import (FEATURE_SCHEMA_VERSION, _load,
                                     _manifest, _record)

    class T(unittest.TestCase):
        def setUp(self):
            self.model = _load(_manifest(), allow_fixture=True)

        def rec(self, **kw):
            r = _record(**kw)
            return SimpleNamespace(
                **vars(r), contract_mini="WINZ26", contract_full="INDZ26",
                decision_at=33311)

        def test_accept_envelope_plot_only(self):
            env = signal_envelope(self.model, self.rec())
            self.assertEqual((env.decision, env.profit_plot_value),
                             ("ACCEPT", 1))
            self.assertFalse(env.executable or env.order_permission)

        def test_abstain_plot_zero(self):
            env = signal_envelope(self.model,
                                  self.rec(session="2026-11-09"))
            self.assertEqual((env.decision, env.profit_plot_value),
                             ("ABSTAIN", 0))

        def test_contract_mismatch_rejected(self):
            r = self.rec()
            r.contract_full = "DOLF27"
            with self.assertRaises(ValueError):
                signal_envelope(self.model, r)

        def test_no_order_surface(self):
            for name in ("buy", "sell", "order", "submit", "consume",
                         "build_plan", "execute"):
                self.assertNotIn(name, globals())
            self.assertEqual(ENGINE_MAP[-1][1], "visualizacao_sem_ordem")

    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(T))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_self_test())
