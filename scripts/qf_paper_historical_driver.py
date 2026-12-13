#!/usr/bin/env python3
"""Driver de ensaio historico paper (issue #3, 7681706000).

Configuracao CONGELADA (dataclass frozen + fingerprint SHA-256 conferido
antes/depois da rodada): nenhum parametro e otimizado, ajustado ou
selecionado a partir do resultado. O driver apenas executa, em ordem
cronologica, os eventos fornecidos (barras + sinal ja decidido fora
daqui) sobre o IntegratedPaperBroker, forcando a transicao de sessao
(roll_session) a cada mudanca de data America/Sao_Paulo — inclusive
quando flat (sem posicao aberta), para contadores diarios nunca
atravessarem o pregão sem reset auditavel.

Relatorio (dict JSON-serializavel, so agregados + ledger de fills):
cobertura (sessoes, eventos, minutos faltantes no span observado),
ordens tentadas/aceitas, rejeicoes por motivo, fills, custos,
bruto/liquido, saldo final e reconciliacao independente
(liquido = bruto - custos; saldo = caixa inicial + liquido;
caixa do broker confere quando flat). Fill sintetico/historico nao e
execucao de mercado. Somente simulacao, sem ordens reais.
"""
import argparse
import hashlib
import json
import unittest
from collections import Counter
from dataclasses import dataclass, FrozenInstanceError
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from qf_paper_gate import Policy, SP_TZ, TradePlan
from qf_paper_integration import IntegratedPaperBroker, IngestionVerifier


@dataclass(frozen=True)
class FrozenConfig:
    """Parametros do ensaio. Congelados: mudar = novo ensaio."""
    asset: str = "WIN"
    contract: str = "WINZ26"
    quantity: int = 1
    stop_offset_ticks: int = 10
    target_offset_ticks: int = 20
    max_hold_minutes: int = 3
    cost_brl: Decimal = Decimal("1")
    slippage_ticks: int = 1
    config_version: str = "qf019-frozen"
    policy_version: str = "qf-policy-v1"
    initial_cash_brl: Decimal = Decimal("10000")
    source: str = "profit-export"
    authorized_use_ref: str = "uso-pesquisa-titular"
    plan_valid_minutes: int = 5

    def fingerprint(self):
        canon = {k: str(v) for k, v in sorted(self.__dict__.items())}
        return hashlib.sha256(json.dumps(
            canon, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class HistoricalEvent:
    at: datetime                 # tz-aware; sessao = data SP
    price_ticks: int             # preco observado (inteiro, ticks)
    side: int = 0                # sinal ja decidido: +1/-1/0 sem ordem
    contract: str = None         # default: config.contract


def run_historical(events, config=FrozenConfig()):
    """Executa o ensaio. Retorna relatorio agregado reconciliado."""
    events = list(events)
    for prev, cur in zip(events, events[1:]):
        if cur.at < prev.at:
            raise ValueError("eventos_fora_de_ordem_cronologica")
    config_hash_before = config.fingerprint()
    policy = Policy(version=config.policy_version)
    ingestion = IngestionVerifier({config.source})
    now = [events[0].at if events else datetime.now(SP_TZ)]
    broker = IntegratedPaperBroker(
        clock=lambda: now[0], policy=policy,
        approved_configs={config.config_version: config.policy_version},
        ingestion=ingestion, initial_cash=config.initial_cash_brl)

    coverage = {}                # sessao -> {events, first, last, minutes:set}
    orders_attempted = orders_accepted = 0
    rejections = Counter()
    session_transitions = []     # inclusive flat
    current_session = None
    last_price = {}
    seq = 0

    for ev in events:
        if ev.at.tzinfo is None:
            raise ValueError("evento_sem_fuso")
        contract = ev.contract or config.contract
        session = ev.at.astimezone(SP_TZ).date().isoformat()
        now[0] = ev.at
        cov = coverage.setdefault(session, {"events": 0, "minutes": set()})
        cov["events"] += 1
        cov["minutes"].add(ev.at.astimezone(SP_TZ).replace(second=0, microsecond=0))
        last_price[contract] = ev.price_ticks

        if current_session is None:
            current_session = session
            broker.session = session
            broker._session_floor = session
        elif session != current_session:
            # Transicao obrigatoria mesmo flat: roll fecha posicoes da
            # sessao anterior (preco observado) e zera contadores.
            flat_before = not broker.open_positions()
            results = broker.roll_session(session, dict(last_price))
            session_transitions.append({
                "from": current_session, "to": session,
                "flat_before": flat_before,
                "closed": sum(1 for r in results if r[1]),
                "failures": [str(r[2]) for r in results if not r[1]]})
            current_session = session

        # tempo/stop/alvo sobre preco observado
        broker.on_tick(dict(last_price))

        if ev.side in (1, -1):
            seq += 1
            orders_attempted += 1
            payload = json.dumps(
                {"at": ev.at.isoformat(), "contract": contract,
                 "price_ticks": ev.price_ticks, "side": ev.side,
                 "config": config_hash_before},
                sort_keys=True).encode()
            evidence = ingestion.ingest(payload, config.source, ev.at,
                                         config.authorized_use_ref)
            plan = TradePlan(
                asset=config.asset, contract=contract, side=ev.side,
                quantity=config.quantity, entry_ref_ticks=ev.price_ticks,
                stop_ticks=ev.price_ticks - ev.side * config.stop_offset_ticks,
                target_ticks=ev.price_ticks + ev.side * config.target_offset_ticks,
                max_hold_minutes=config.max_hold_minutes, created_at=ev.at,
                valid_until=ev.at + timedelta(minutes=config.plan_valid_minutes),
                session=session, config_version=config.config_version,
                cost_brl=config.cost_brl, slippage_ticks=config.slippage_ticks,
                data_hash=evidence.data_hash, data_timestamp=evidence.data_timestamp,
                decision_id=f"hist-{seq}", idempotency_key=f"hist-{seq}")
            ok, info = broker.enter(plan, evidence, f"hist-entry-{seq}")
            if ok:
                orders_accepted += 1
            else:
                rejections[str(info)] += 1

    status = broker.status()
    exits = [f for f in broker.fills if f.kind == "exit"]
    gross = sum((f.gross_brl for f in exits), Decimal("0"))
    costs = sum((f.cost_brl for f in exits), Decimal("0"))
    net = sum((f.net_brl for f in exits), Decimal("0"))
    balance = broker.balance_brl
    reconciled = (
        net == gross - costs
        and balance == config.initial_cash_brl + net
        and status["reconciled"]
        and config.fingerprint() == config_hash_before)
    cov_report = {}
    for session, cov in sorted(coverage.items()):
        minutes = sorted(cov["minutes"])
        span = int((minutes[-1] - minutes[0]).total_seconds() // 60) + 1
        cov_report[session] = {
            "events": cov["events"], "minutes_observed": len(minutes),
            "minutes_missing_in_span": span - len(minutes),
            "first": minutes[0].isoformat(), "last": minutes[-1].isoformat()}
    return {
        "mode": "PAPER_ONLY_HISTORICAL",
        "config_fingerprint": config_hash_before,
        "config_unchanged": config.fingerprint() == config_hash_before,
        "broker_source": status["broker_source"],
        "coverage": cov_report,
        "sessions": len(cov_report),
        "session_transitions": session_transitions,
        "orders_attempted": orders_attempted,
        "orders_accepted": orders_accepted,
        "rejections": dict(sorted(rejections.items())),
        "fills": [{"fill_id": f.fill_id, "kind": f.kind, "contract": f.contract,
                   "side": f.side, "quantity": f.quantity,
                   "price_ticks": f.price_ticks, "at": f.at.isoformat(),
                   "reason": f.reason, "gross_brl": str(f.gross_brl),
                   "cost_brl": str(f.cost_brl), "net_brl": str(f.net_brl)}
                  for f in broker.fills],
        "gross_brl": str(gross), "costs_brl": str(costs),
        "net_brl": str(net), "initial_cash_brl": str(config.initial_cash_brl),
        "final_balance_brl": str(balance),
        "broker_cash": status["broker_cash"],
        "open_positions": status["open_positions"],
        "reconciled": reconciled,
    }


class DriverTest(unittest.TestCase):
    def setUp(self):
        self.tz = timezone(timedelta(hours=-3))

    def ev(self, day, hh, mm, price, side=0):
        return HistoricalEvent(
            at=datetime(2026, 12, day, hh, mm, tzinfo=self.tz),
            price_ticks=price, side=side)

    def test_ensaio_dois_pregoes_transicao_flat_e_reconciliacao(self):
        events = [
            self.ev(14, 10, 0, 34000, side=1),    # entra long
            self.ev(14, 10, 1, 34000, side=1),    # rejeitada: exposicao duplicada
            self.ev(14, 10, 2, 34025),            # alvo (34020) -> sai observado
            self.ev(14, 10, 5, 34010),            # cobertura com lacuna 10:03-10:04
            self.ev(15, 10, 0, 34100),            # novo pregao, flat: transicao mesmo assim
            self.ev(15, 10, 1, 34100, side=-1),   # entra short no novo pregao
            self.ev(15, 10, 4, 34100),            # prazo 3min -> zeragem
        ]
        report = run_historical(events)
        self.assertTrue(report["config_unchanged"])
        self.assertEqual(report["sessions"], 2)
        self.assertEqual(len(report["session_transitions"]), 1)
        self.assertTrue(report["session_transitions"][0]["flat_before"])
        self.assertEqual(report["orders_attempted"], 3)
        self.assertEqual(report["orders_accepted"], 2)
        self.assertEqual(sum(report["rejections"].values()), 1)
        self.assertEqual(report["coverage"]["2026-12-14"]["minutes_missing_in_span"], 2)
        self.assertEqual(len(report["fills"]), 4)  # 2 entradas + 2 saidas
        # long: entrada 34001, saida observada 34025-1=34024 -> bruto 23, custo 1
        # short: entrada 34099, saida prazo observada 34100+1=34101 -> bruto -2, custo 1
        self.assertEqual(Decimal(report["gross_brl"]), Decimal("21"))
        self.assertEqual(Decimal(report["costs_brl"]), Decimal("2"))
        self.assertEqual(Decimal(report["net_brl"]), Decimal("19"))
        self.assertEqual(Decimal(report["final_balance_brl"]), Decimal("10019"))
        self.assertTrue(report["reconciled"])
        self.assertEqual(report["open_positions"], {})

    def test_config_congelada_e_ordem_cronologica(self):
        config = FrozenConfig()
        with self.assertRaises(FrozenInstanceError):
            config.quantity = 2
        self.assertNotEqual(config.fingerprint(),
                            FrozenConfig(quantity=2).fingerprint())
        with self.assertRaises(ValueError):
            run_historical([self.ev(14, 10, 1, 34000),
                            self.ev(14, 10, 0, 34000)])

    def test_sem_eventos_relatorio_vazio_reconciliado(self):
        report = run_historical([])
        self.assertEqual(report["sessions"], 0)
        self.assertEqual(report["orders_attempted"], 0)
        self.assertTrue(report["reconciled"])


def self_test():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DriverTest)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    print(f"qf_paper_historical_driver self-test: {result.testsRun} testes OK")
    return result.testsRun


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
    else:
        parser.print_help()
