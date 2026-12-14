#!/usr/bin/env python3
"""Integracao C1 + QF-entry-quality-v1 (issue #3, 7685404969/7685470087).

Somente simulacao/pesquisa, sem ordens reais, sem alterar
main/QF019/v2 e sem mudar pesos/limiares congelados do filtro.

O que integra
-------------
- Referencia C1 congelada: sinal base F0, horizonte temporal de
  5 minutos, stop 50 pontos (10 ticks WIN), alvo 100 pontos
  (20 ticks), teto de 10 operacoes/dia, 1 contrato, janela de
  entrada com sinal >= 09:15 e abertura de entrada <= 13:45
  (America/Sao_Paulo), flat-by 14:00, custo WIN R$0,51 ida e
  volta cobrado uma vez e derrapagem separada de 1 tick/perna.
- Tratamento: o mesmo C1, mas a entrada so e emitida se o filtro
  causal de `qf_entry_quality` aceitar o sinal (decisao no
  fechamento da barra T, entrada no Open de T+1 consecutivo).
  Pesos 0,45/0,25/0,20/0,10 e limiar 0,20 sao os congelados do
  modulo; config divergente e rejeitada (mudanca = nova hipotese).
- Execucao dos dois bracos pelo driver historico paper original
  (`qf_paper_historical_driver.run_historical`): gate, broker
  paper, stop/alvo/prazo avaliados nos precos contemporaneos
  (Open de cada minuto), sem presumir ordem intrabarra.

Cobertura comum (mascara causal)
--------------------------------
- TODOS os eventos de preco sao preservados nos dois bracos
  (barras mascaradas continuam servindo como preco de saida).
- Oportunidade com dado do filtro indisponivel (agressao
  ausente/zero na barra ou na continuidade, warmup, lacuna de
  continuidade, valor nao finito) e mascarada nos DOIS bracos:
  nem controle nem tratamento entram. Rejeicao economica
  (score/imb/resposta/absorcao) permanece no controle e sai do
  tratamento. Inelegivel/fora da janela/sem barra seguinte
  tambem nao entra em nenhum braco.
- Sessao com cobertura incompleta (minutos na janela abaixo do
  esperado congelado, default 286 aberturas 09:15-14:00
  inclusive, ou lacuna no span) e excluida antes do ensaio e
  bloqueada pelo driver nos dois bracos, sem maquiar `success`.

Manifesto de agressao nativa
----------------------------
A agressao por barra fechada precisa vir de fonte autorizada com
manifesto explicito: contrato, unidade, relogio e SHA-256 do
payload canonico da serie de agressao (ver `aggression_sha256`).
Divergencia de contrato/unidade/relogio/hash aborta antes do
ensaio (fail-closed); agressao nao e reconstruida de volume total.

Schema diario comum
-------------------
Relatorio com `daily` por sessao (controle, tratamento e delta
de liquido), resumo por braco (operacoes, bruto, taxas, liquido,
estresse +1/+2 ticks por operacao completa, drawdown realizado,
tentativas/aceitas/rejeicoes, reconciled/success do driver),
decisoes do filtro, contagens de cobertura comum e fingerprint
do experimento (config C1 + config do filtro + manifesto +
hashes de codigo). Markout temporal do modulo isolado NAO e
usado aqui: o resultado financeiro vem so dos fills do driver.

Limitacoes: fills historicos nas aberturas M1 nao sao execucao
de mercado (sem fila/spread/latencia alem da derrapagem fixa);
sem dados reais de agressao autorizados e sessoes ineditas
pre-fixadas, isto e integracao testada com sinteticos, nao
evidencia de lucro nem aprovacao financeira. WDO e separado.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unittest
from dataclasses import asdict, dataclass
from datetime import datetime, time
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from qf_entry_quality import (  # noqa: E402
    Bar, EntryQualityConfig, evaluate_signal)
from qf_paper_gate import Policy  # noqa: E402
from qf_paper_historical_driver import (  # noqa: E402
    FrozenConfig, HistoricalEvent, code_hashes, run_historical)
from qf_paper_integration import BROKER_SOURCE  # noqa: E402

EXPERIMENT_ID = "QF-C1-quality-v1"
CONFIG_VERSION = "qf-c1-quality-v1"
POLICY_VERSION = "qf-policy-v2"
# Manifesto de agressao: valores exatos exigidos (fail-closed).
AGGRESSION_UNIT = "contratos_por_barra_fechada"
AGGRESSION_CLOCK = "America/Sao_Paulo_inicio_minuto_barra_fechada"
EXPECTED_MINUTES_DEFAULT = 286  # aberturas 09:15-14:00 inclusive

_MOTIVOS_INDISPONIVEIS = {
    "agressao_ausente_ou_zero", "agressao_ausente_continuidade",
    "warmup_insuficiente", "lacuna_continuidade", "valor_nao_finito",
}


@dataclass(frozen=True)
class AggressionManifest:
    """Proveniencia da agressao nativa por barra fechada."""

    contract: str
    unit: str
    clock: str
    sha256: str
    source: str

    def __post_init__(self):
        if not isinstance(self.contract, str) or not self.contract:
            raise ValueError("manifesto_contrato_invalido")
        if self.unit != AGGRESSION_UNIT:
            raise ValueError(f"manifesto_unidade_divergente:{self.unit!r}")
        if self.clock != AGGRESSION_CLOCK:
            raise ValueError(f"manifesto_relogio_divergente:{self.clock!r}")
        if not isinstance(self.sha256, str) or not re.fullmatch(
                r"[0-9a-f]{64}", self.sha256.strip().lower()):
            raise ValueError("manifesto_sha256_invalido")
        if not isinstance(self.source, str) or not self.source:
            raise ValueError("manifesto_fonte_ausente")


def _canon_number(v) -> str:
    return "null" if v is None else repr(float(v))


def aggression_sha256(bars: list[Bar]) -> str:
    """Hash canonico da serie de agressao (timestamp SP + compra/venda)."""
    lines = [f"{b.at.isoformat()}|{_canon_number(b.agressao_compra)}"
             f"|{_canon_number(b.agressao_venda)}" for b in bars]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def bars_sha256(bars: list[Bar]) -> str:
    lines = ["|".join([
        b.at.isoformat(), str(b.open_ticks), str(b.high_ticks),
        str(b.low_ticks), str(b.close_ticks),
        _canon_number(b.agressao_compra), _canon_number(b.agressao_venda),
        str(b.sinal_base), str(b.elegivel)]) for b in bars]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def _c1_config(contract: str, expected_minutes: int) -> FrozenConfig:
    """C1 congelado: F0, stop 50pts, alvo 100pts, 5min, cap via policy."""
    return FrozenConfig(
        asset="WIN", contract=contract, quantity=1,
        stop_offset_ticks=10,        # 50 pontos WIN
        target_offset_ticks=20,      # 100 pontos WIN
        max_hold_minutes=5,          # horizonte C1
        cost_brl=Decimal("0.51"), slippage_ticks=1,
        config_version=CONFIG_VERSION, experiment_id=EXPERIMENT_ID,
        policy_version=POLICY_VERSION, signal_column="F0",
        expected_minutes_per_session=expected_minutes)


def _c1_policy() -> Policy:
    # Corte comum de entrada 13:45 (sinal 13:44 -> entrada 13:45;
    # flat-by 14:00 com horizonte de 5min sem exceder a sessao).
    return Policy(version=POLICY_VERSION, max_trades_per_session=10,
                  entry_start=time(9, 15), entry_end=time(13, 45),
                  flat_by=time(14, 0))


def _session_meta(bars: list[Bar], expected_minutes: int) -> dict:
    """Cobertura por sessao no formato do driver (exclusao pre-definida)."""
    meta = {}
    for session in sorted({b.at.date().isoformat() for b in bars}):
        window = [b for b in bars if b.at.date().isoformat() == session
                  and time(9, 15) <= b.at.time() <= time(14, 0)]
        span_missing = 0
        if window:
            span = int((window[-1].at - window[0].at).total_seconds() // 60) + 1
            span_missing = span - len(window)
        reasons = []
        if len(window) < expected_minutes:
            reasons.append("minutos_janela_abaixo_do_esperado")
        if span_missing:
            reasons.append("lacuna_no_span")
        coverage_ok = not reasons
        eligible_minutes = sum(1 for b in window if b.elegivel)
        meta[session] = {
            "expected_minutes": expected_minutes,
            "joined_minutes_in_window": len(window),
            "eligible_minutes": eligible_minutes,
            "price_only_in_window": 0,
            "signal_only_in_window": 0,
            "open_mismatches": 0,
            "coverage_ok": coverage_ok,
            "eligible": bool(coverage_ok and eligible_minutes > 0),
            "excluded": not coverage_ok,
            "reasons": reasons,
        }
    return meta


def _arm_events(bars, entry_map, arm, contract, manifest):
    """Eventos de preco de TODAS as barras; lado so na entrada do braco."""
    events = []
    for bar in bars:
        side, signal_at, payload = 0, None, None
        entry = entry_map.get(bar.at)
        if entry is not None:
            decision, signal_bar = entry
            side = decision.side if (arm == "controle" or decision.accepted) else 0
            if side:
                signal_at = signal_bar.at
                payload = json.dumps({
                    "experiment_id": EXPERIMENT_ID, "arm": arm,
                    "candidate_id": EntryQualityConfig().candidate_id,
                    "aggression_manifest_sha256": manifest.sha256,
                    "signal_bar": {
                        "at": signal_bar.at.isoformat(),
                        "open_ticks": signal_bar.open_ticks,
                        "high_ticks": signal_bar.high_ticks,
                        "low_ticks": signal_bar.low_ticks,
                        "close_ticks": signal_bar.close_ticks,
                        "agressao_compra": signal_bar.agressao_compra,
                        "agressao_venda": signal_bar.agressao_venda,
                        "sinal_base_f0": signal_bar.sinal_base},
                    "decision": {"accepted": decision.accepted,
                                 "reason": decision.reason,
                                 "score": decision.score,
                                 "features": decision.features},
                    # causal: da barra de entrada so timestamp + Open
                    "entry_bar_open_only": [bar.at.isoformat(),
                                            bar.open_ticks]},
                    sort_keys=True, separators=(",", ":")).encode()
        events.append(HistoricalEvent(
            at=bar.at, price_ticks=bar.open_ticks, side=side,
            contract=contract,
            eligible=True if side else bar.elegivel,
            signal_at=signal_at,
            data_timestamp=bar.at if side else None,
            payload=payload))
    return events


def _arm_summary(report: dict) -> dict:
    exits = [f for f in report["fills"] if f["kind"] == "exit"]
    net = Decimal(report["net_brl"])
    acumulado = pico = drawdown = Decimal("0")
    for f in exits:  # fills ja em ordem cronologica do driver
        acumulado += Decimal(f["net_brl"])
        pico = max(pico, acumulado)
        drawdown = max(drawdown, pico - acumulado)
    trades = len(exits)
    return {
        "operacoes_encerradas": trades,
        "orders_attempted": report["orders_attempted"],
        "orders_accepted": report["orders_accepted"],
        "rejections": report["rejections"],
        "gross_brl": report["gross_brl"],
        "fees_brl": report["costs_brl"],
        "net_brl": report["net_brl"],
        # estresse: tick WIN = R$1/contrato, por operacao completa
        "net_mais1tick_brl": str(net - trades),
        "net_mais2ticks_brl": str(net - 2 * trades),
        "drawdown_brl": str(drawdown),
        "terminal_open_positions": report["terminal_open_positions"],
        "reconciled": report["reconciled"],
        "success": report["success"],
        "success_reasons": report["success_reasons"],
        "excluded_sessions": report["excluded_sessions"],
        "broker_source": report["broker_source"],
        "broker_original": report["broker_original"],
    }


def _daily(bars, reports: dict) -> list[dict]:
    sessions = sorted({b.at.date().isoformat() for b in bars})
    per_arm = {}
    for arm, report in reports.items():
        days = {s: {"operacoes_encerradas": 0, "gross": Decimal("0"),
                    "fees": Decimal("0"), "net": Decimal("0")}
                for s in sessions}
        for f in report["fills"]:
            if f["kind"] != "exit":
                continue
            day = days.setdefault(f["at"][:10], {
                "operacoes_encerradas": 0, "gross": Decimal("0"),
                "fees": Decimal("0"), "net": Decimal("0")})
            day["operacoes_encerradas"] += 1
            day["gross"] += Decimal(f["gross_brl"])
            day["fees"] += Decimal(f["cost_brl"])
            day["net"] += Decimal(f["net_brl"])
        per_arm[arm] = days
    daily = []
    for session in sorted(set(per_arm["controle"]) | set(per_arm["tratamento"])):
        row = {"session": session}
        for arm in ("controle", "tratamento"):
            d = per_arm[arm].get(session) or {
                "operacoes_encerradas": 0, "gross": Decimal("0"),
                "fees": Decimal("0"), "net": Decimal("0")}
            row[arm] = {"operacoes_encerradas": d["operacoes_encerradas"],
                        "gross_brl": str(d["gross"]),
                        "fees_brl": str(d["fees"]),
                        "net_brl": str(d["net"])}
        row["delta_net_brl"] = str(
            Decimal(row["tratamento"]["net_brl"])
            - Decimal(row["controle"]["net_brl"]))
        daily.append(row)
    return daily


def run_experiment(bars: list[Bar], manifest: AggressionManifest,
                   quality_config: EntryQualityConfig = EntryQualityConfig(),
                   expected_minutes_per_session: int = EXPECTED_MINUTES_DEFAULT,
                   require_original_broker: bool = False) -> dict:
    """C1 controle vs C1+Quality, mesma cobertura/custos/driver.

    Fail-closed: manifesto divergente, pesos nao congelados, barras
    fora de ordem/duplicadas ou esperado invalido abortam antes.
    """
    if quality_config != EntryQualityConfig():
        raise ValueError("pesos_limiares_nao_congelados_mudanca_e_nova_hipotese")
    if type(expected_minutes_per_session) is not int \
            or expected_minutes_per_session <= 0:
        raise ValueError("expected_minutes_per_session_invalido")
    if any(not isinstance(b, Bar) for b in bars):
        raise ValueError("barra_tipo_invalido")
    ats = [b.at for b in bars]
    if ats != sorted(ats) or len(set(ats)) != len(ats):
        raise ValueError("barras_fora_de_ordem_ou_duplicadas")
    actual_sha = aggression_sha256(bars)
    if manifest.sha256.strip().lower() != actual_sha:
        raise ValueError(
            f"manifesto_agressao_divergente:esperado={manifest.sha256}"
            f":obtido={actual_sha}")

    decisions = [(i, evaluate_signal(bars, i, quality_config))
                 for i in range(len(bars)) if bars[i].sinal_base != 0]
    entry_map, counts = {}, {
        "sinais_base_f0": len(decisions),
        "aceitas": 0, "rejeitadas_economicas": 0,
        "indisponiveis_mascaradas_dois_bracos": 0, "fora_universo": 0}
    for i, d in decisions:
        if d.cobertura_comum:
            # universo comum: controle entra; tratamento so se aceita.
            # Decision.entry_at so vem na aceita; a entrada e a barra
            # seguinte ja validada (consecutiva, ate o corte) na decisao.
            entry_map[bars[i + 1].at] = (d, bars[i])
            counts["aceitas" if d.accepted else "rejeitadas_economicas"] += 1
        elif d.reason in _MOTIVOS_INDISPONIVEIS:
            counts["indisponiveis_mascaradas_dois_bracos"] += 1
        else:
            counts["fora_universo"] += 1

    config = _c1_config(manifest.contract, expected_minutes_per_session)
    policy = _c1_policy()
    meta = _session_meta(bars, expected_minutes_per_session)
    source_hashes = {"aggression_sha256": actual_sha,
                     "bars_sha256": bars_sha256(bars)}
    reports = {}
    for arm in ("controle", "tratamento"):
        events = _arm_events(bars, entry_map, arm, manifest.contract, manifest)
        reports[arm] = run_historical(
            events, config=config, policy=policy,
            require_original_broker=require_original_broker,
            session_meta=meta, source_hashes=source_hashes)

    here = Path(__file__).resolve().parent
    hashes = dict(code_hashes())
    for name in ("qf_entry_quality", "qf_c1_quality_experiment"):
        hashes[name] = hashlib.sha256(
            (here / f"{name}.py").read_bytes()).hexdigest()
    fingerprint = hashlib.sha256(json.dumps({
        "experiment_id": EXPERIMENT_ID,
        "driver_config_fingerprint": config.fingerprint(policy),
        "quality_config_fingerprint": quality_config.fingerprint(),
        "manifest": asdict(manifest), "code_hashes": hashes,
        "broker_source": BROKER_SOURCE},
        sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    controle, tratamento = (_arm_summary(reports[a])
                            for a in ("controle", "tratamento"))
    return {
        "mode": "PAPER_ONLY_HISTORICAL",
        "experiment_id": EXPERIMENT_ID,
        "candidate_id": quality_config.candidate_id,
        "experiment_fingerprint": fingerprint,
        "manifest": {**asdict(manifest), "verified": True},
        "source_hashes": source_hashes,
        "c1": {"signal": "F0", "horizonte_min": 5, "stop_pontos": 50,
               "alvo_pontos": 100, "teto_dia": 10, "contratos": 1,
               "entrada_corte": "13:45", "flat_by": "14:00",
               "custo_brl_ida_volta": "0.51",
               "derrapagem_ticks_por_perna": 1},
        "quality_weights": {
            "peso_imb": quality_config.peso_imb,
            "peso_eficiencia": quality_config.peso_eficiencia,
            "peso_continuidade": quality_config.peso_continuidade,
            "peso_deslocamento": quality_config.peso_deslocamento,
            "limiar_score": quality_config.limiar_score,
            "config_fingerprint": quality_config.fingerprint()},
        "expected_minutes_per_session": expected_minutes_per_session,
        "cobertura_comum": counts,
        "decisoes": [{
            "signal_at": d.signal_at.isoformat(), "side": d.side,
            "accepted": d.accepted, "reason": d.reason,
            "score": d.score, "cobertura_comum": d.cobertura_comum,
            "entry_at": (bars[i + 1].at.isoformat() if d.cobertura_comum
                         else None)}
            for i, d in decisions],
        "controle": controle,
        "tratamento": tratamento,
        "delta_net_brl": str(Decimal(tratamento["net_brl"])
                             - Decimal(controle["net_brl"])),
        "daily": _daily(bars, reports),
        "code_hashes": hashes,
        "broker_source": BROKER_SOURCE,
        "limitacoes": [
            "fills nas aberturas M1 via driver paper; sem fila/spread/"
            "latencia alem da derrapagem fixa de 1 tick/perna",
            "ocupacao/teto diferem entre bracos; delta e de politica "
            "completa, nao isola causalidade do filtro",
            "pesos/limiares congelados; validar em sessoes ineditas "
            "pre-fixadas com agressao nativa autorizada",
            "sem aprovacao financeira; WDO separado",
        ],
    }


def _bars_from_json(payload: dict) -> tuple[list[Bar], AggressionManifest, int]:
    manifest = AggressionManifest(**payload["manifest"])
    bars = [Bar(
        at=datetime.fromisoformat(b["at"]),
        open_ticks=b["open_ticks"], high_ticks=b["high_ticks"],
        low_ticks=b["low_ticks"], close_ticks=b["close_ticks"],
        agressao_compra=b.get("agressao_compra"),
        agressao_venda=b.get("agressao_venda"),
        sinal_base=b.get("sinal_base", 0),
        elegivel=b.get("elegivel", True)) for b in payload["bars"]]
    expected = payload.get("expected_minutes_per_session",
                           EXPECTED_MINUTES_DEFAULT)
    return bars, manifest, expected


# ---------------------------------------------------------------- testes
def _bar(minute, open_t, close_t, buy=800.0, sell=200.0, side=0, **kw):
    from qf_entry_quality import SP_TZ
    return Bar(at=datetime(2026, 12, 11, 10, minute, tzinfo=SP_TZ),
               open_ticks=open_t, close_ticks=close_t,
               high_ticks=max(open_t, close_t) + 2,
               low_ticks=min(open_t, close_t) - 2,
               agressao_compra=buy, agressao_venda=sell,
               sinal_base=side, **kw)


def _serie(n=12, signal_buy=800.0, signal_sell=200.0):
    """Continuidade compradora; sinal F0 +1 na barra 3, preco +4/barra."""
    bars, preco = [], 34000
    for m in range(n):
        kw = {}
        if m == 3:
            kw = {"buy": signal_buy, "sell": signal_sell, "side": 1}
        bars.append(_bar(m, preco, preco + 4, **kw))
        preco += 4
    return bars


def _manifest(bars, **over):
    base = {"contract": "WINZ26", "unit": AGGRESSION_UNIT,
            "clock": AGGRESSION_CLOCK, "sha256": aggression_sha256(bars),
            "source": "sintetico-teste"}
    base.update(over)
    return AggressionManifest(**base)


class C1QualityTest(unittest.TestCase):
    def run_exp(self, bars, **kw):
        kw.setdefault("expected_minutes_per_session", len(bars))
        return run_experiment(bars, _manifest(bars), **kw)

    def test_aceita_entra_nos_dois_bracos_e_fecha(self):
        r = self.run_exp(_serie())
        self.assertEqual(r["cobertura_comum"]["aceitas"], 1)
        for arm in ("controle", "tratamento"):
            self.assertEqual(r[arm]["orders_attempted"], 1, arm)
            self.assertEqual(r[arm]["orders_accepted"], 1, arm)
            self.assertEqual(r[arm]["operacoes_encerradas"], 1, arm)
            self.assertEqual(r[arm]["terminal_open_positions"], 0, arm)
            self.assertTrue(r[arm]["reconciled"], arm)
            self.assertTrue(r[arm]["success"], (arm, r[arm]))
            self.assertEqual(r[arm]["fees_brl"], "0.51", arm)
        self.assertEqual(r["delta_net_brl"], "0.00")
        self.assertEqual(len(r["daily"]), 1)
        self.assertEqual(r["daily"][0]["delta_net_brl"], "0.00")
        # estresse +1/+2 ticks por operacao completa (tick = R$1)
        net = Decimal(r["tratamento"]["net_brl"])
        self.assertEqual(Decimal(r["tratamento"]["net_mais1tick_brl"]), net - 1)
        self.assertEqual(Decimal(r["tratamento"]["net_mais2ticks_brl"]), net - 2)

    def test_rejeicao_economica_fica_so_no_controle(self):
        # agressao vendedora dominante no sinal: imb alinhado negativo
        r = self.run_exp(_serie(signal_buy=200.0, signal_sell=800.0))
        self.assertEqual(r["cobertura_comum"]["rejeitadas_economicas"], 1)
        self.assertEqual(r["controle"]["orders_attempted"], 1)
        self.assertEqual(r["tratamento"]["orders_attempted"], 0)
        self.assertEqual(r["tratamento"]["operacoes_encerradas"], 0)

    def test_indisponivel_mascara_dois_bracos(self):
        bars = _serie(signal_buy=None, signal_sell=None)
        r = self.run_exp(bars)
        self.assertEqual(
            r["cobertura_comum"]["indisponiveis_mascaradas_dois_bracos"], 1)
        self.assertEqual(r["controle"]["orders_attempted"], 0)
        self.assertEqual(r["tratamento"]["orders_attempted"], 0)

    def test_manifesto_divergente_aborta(self):
        bars = _serie()
        with self.assertRaisesRegex(ValueError, "manifesto_agressao_divergente"):
            run_experiment(bars, _manifest(bars, sha256="0" * 64),
                           expected_minutes_per_session=len(bars))
        with self.assertRaisesRegex(ValueError, "manifesto_unidade_divergente"):
            _manifest(bars, unit="volume_total")
        with self.assertRaisesRegex(ValueError, "manifesto_relogio_divergente"):
            _manifest(bars, clock="UTC")

    def test_pesos_nao_congelados_rejeitados(self):
        bars = _serie()
        alterada = EntryQualityConfig(peso_imb=0.40, peso_eficiencia=0.30)
        with self.assertRaisesRegex(ValueError, "pesos_limiares_nao_congelados"):
            run_experiment(bars, _manifest(bars), quality_config=alterada,
                           expected_minutes_per_session=len(bars))
        r = self.run_exp(bars)
        self.assertEqual(r["quality_weights"]["peso_imb"], 0.45)
        self.assertEqual(r["quality_weights"]["limiar_score"], 0.20)
        self.assertEqual(r["quality_weights"]["config_fingerprint"],
                         EntryQualityConfig().fingerprint())

    def test_sessao_incompleta_excluida_sem_maquiar_success(self):
        bars = _serie()  # 12 minutos << 286 esperados
        r = run_experiment(bars, _manifest(bars))
        for arm in ("controle", "tratamento"):
            self.assertEqual(r[arm]["orders_accepted"], 0, arm)
            self.assertFalse(r[arm]["success"], arm)
            self.assertEqual(r[arm]["excluded_sessions"], ["2026-12-11"], arm)

    def test_invariancia_hlc_barra_entrada(self):
        bars = _serie()
        mutadas = list(bars)
        entrada = bars[4]  # barra de entrada: so o Open pode importar
        mutadas[4] = Bar(at=entrada.at, open_ticks=entrada.open_ticks,
                         high_ticks=entrada.open_ticks + 500,
                         low_ticks=entrada.open_ticks - 500,
                         close_ticks=entrada.open_ticks - 400,
                         agressao_compra=entrada.agressao_compra,
                         agressao_venda=entrada.agressao_venda,
                         sinal_base=0, elegivel=True)
        r1, r2 = self.run_exp(bars), self.run_exp(mutadas)
        self.assertEqual(r1["decisoes"], r2["decisoes"])
        self.assertEqual(r1["tratamento"]["net_brl"],
                         r2["tratamento"]["net_brl"])

    def test_barras_duplicadas_rejeitadas(self):
        bars = _serie()
        with self.assertRaisesRegex(ValueError, "duplicadas"):
            run_experiment(bars + [bars[-1]], _manifest(bars + [bars[-1]]),
                           expected_minutes_per_session=len(bars))

    def test_json_roundtrip(self):
        bars = _serie()
        payload = {
            "manifest": asdict(_manifest(bars)),
            "expected_minutes_per_session": len(bars),
            "bars": [{"at": b.at.isoformat(), "open_ticks": b.open_ticks,
                      "high_ticks": b.high_ticks, "low_ticks": b.low_ticks,
                      "close_ticks": b.close_ticks,
                      "agressao_compra": b.agressao_compra,
                      "agressao_venda": b.agressao_venda,
                      "sinal_base": b.sinal_base, "elegivel": b.elegivel}
                     for b in bars]}
        bars2, manifest2, expected = _bars_from_json(payload)
        r = run_experiment(bars2, manifest2,
                           expected_minutes_per_session=expected)
        self.assertEqual(r["tratamento"]["operacoes_encerradas"], 1)


def self_test(require_original_broker=False):
    if require_original_broker and BROKER_SOURCE != "futures_lab.paper":
        raise SystemExit(
            f"broker original exigido, mas fonte e {BROKER_SOURCE}: "
            "futures_lab.paper nao encontrado no checkout")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(C1QualityTest)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    print(f"qf_c1_quality_experiment self-test: {result.testsRun} testes OK "
          f"(broker: {BROKER_SOURCE})")
    return result.testsRun


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--require-original-broker", action="store_true",
                        help="CI: falha se futures_lab.paper nao for o broker")
    parser.add_argument("--input-json",
                        help="JSON {manifest, bars, expected_minutes_per_session}")
    args = parser.parse_args()
    if args.self_test:
        self_test(require_original_broker=args.require_original_broker)
    elif args.input_json:
        payload = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
        bars, manifest, expected = _bars_from_json(payload)
        report = run_experiment(
            bars, manifest, expected_minutes_per_session=expected,
            require_original_broker=args.require_original_broker)
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        parser.print_help()
