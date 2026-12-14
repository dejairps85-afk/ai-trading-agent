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
import math
import re
import sys
import unittest
from dataclasses import asdict, dataclass, replace
from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from qf_entry_quality import (  # noqa: E402
    Bar, EntryQualityConfig, evaluate_signal)
from qf_paper_gate import Policy  # noqa: E402
from qf_paper_historical_driver import (  # noqa: E402
    FrozenConfig, HistoricalEvent, _parse_eligible, _parse_panel,
    _parse_price_ticks, _parse_signal, _parse_ts, code_hashes,
    parse_tsv_panels, run_historical)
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


def _c1_config(contract: str, expected_minutes: int,
               price_sha256: str = None,
               signal_sha256: str = None) -> FrozenConfig:
    """C1 congelado: F0, stop 50pts, alvo 100pts, 5min, cap via policy."""
    return FrozenConfig(
        asset="WIN", contract=contract, quantity=1,
        stop_offset_ticks=10,        # 50 pontos WIN
        target_offset_ticks=20,      # 100 pontos WIN
        max_hold_minutes=5,          # horizonte C1
        cost_brl=Decimal("0.51"), slippage_ticks=1,
        config_version=CONFIG_VERSION, experiment_id=EXPERIMENT_ID,
        policy_version=POLICY_VERSION, signal_column="F0",
        expected_minutes_per_session=expected_minutes,
        expected_price_sha256=price_sha256,
        expected_signal_sha256=signal_sha256)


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
        "trades": trades,
        "operacoes_encerradas": trades,
        "orders_attempted": report["orders_attempted"],
        "orders_accepted": report["orders_accepted"],
        "rejections": report["rejections"],
        "gross_brl": report["gross_brl"],
        "fees_brl": report["costs_brl"],
        "net_brl": report["net_brl"],
        # estresse: tick WIN = R$1/contrato, por operacao completa
        "stress_extra_1_tick_brl": str(net - trades),
        "stress_extra_2_ticks_brl": str(net - 2 * trades),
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


def _daily(bars, reports: dict, included_sessions=None) -> list[dict]:
    # Sessao excluida NAO entra no daily analitico (7685547653);
    # sessao completa sem trades permanece com zeros.
    sessions = sorted(included_sessions) if included_sessions is not None \
        else sorted({b.at.date().isoformat() for b in bars})
    per_arm = {}
    for arm, report in reports.items():
        days = {s: {"operacoes_encerradas": 0, "gross": Decimal("0"),
                    "fees": Decimal("0"), "net": Decimal("0")}
                for s in sessions}
        for f in report["fills"]:
            if f["kind"] != "exit" or f["at"][:10] not in days:
                continue  # fill de sessao excluida nao entra no daily
            day = days[f["at"][:10]]
            day["operacoes_encerradas"] += 1
            day["gross"] += Decimal(f["gross_brl"])
            day["fees"] += Decimal(f["cost_brl"])
            day["net"] += Decimal(f["net_brl"])
        per_arm[arm] = days
    daily = []
    for session in sessions:
        row = {"session": session}
        for arm, label in (("controle", "common_control"),
                           ("tratamento", "quality_v1")):
            d = per_arm[arm][session]
            row[label] = {"trades": d["operacoes_encerradas"],
                          "operacoes_encerradas": d["operacoes_encerradas"],
                          "gross_brl": str(d["gross"]),
                          "fees_brl": str(d["fees"]),
                          "net_brl": str(d["net"])}
        row["paired_session_delta_brl"] = str(
            Decimal(row["quality_v1"]["net_brl"])
            - Decimal(row["common_control"]["net_brl"]))
        row["delta_net_brl"] = row["paired_session_delta_brl"]
        daily.append(row)
    return daily


def run_experiment(bars: list[Bar], manifest: AggressionManifest,
                   quality_config: EntryQualityConfig = EntryQualityConfig(),
                   expected_minutes_per_session: int = EXPECTED_MINUTES_DEFAULT,
                   require_original_broker: bool = False,
                   session_meta: dict = None,
                   source_hashes_extra: dict = None,
                   expected_bars_sha256: str = None) -> dict:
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
    # Hash das barras (inclui F0/elegibilidade): F0 adulterado nao passa
    # quando o hash esperado e fornecido (CLI TSV usa os hashes dos
    # arquivos; ver run_tsv_experiment).
    actual_bars_sha = bars_sha256(bars)
    if expected_bars_sha256 is not None and \
            expected_bars_sha256.strip().lower() != actual_bars_sha:
        raise ValueError(
            f"manifesto_barras_divergente:esperado={expected_bars_sha256}"
            f":obtido={actual_bars_sha}")

    # session_meta original do driver quando vem do adaptador TSV;
    # sessoes excluidas saem ANTES da mascara: fora de oportunidades,
    # entry_map e daily analitico (7685547653).
    meta = session_meta if session_meta is not None else \
        _session_meta(bars, expected_minutes_per_session)
    all_sessions = sorted({b.at.date().isoformat() for b in bars}
                          | set(meta))
    excluded = [s for s in all_sessions
                if (meta.get(s) or {}).get("excluded")]
    included = [s for s in all_sessions if s not in excluded]

    decisions = [(i, evaluate_signal(bars, i, quality_config))
                 for i in range(len(bars)) if bars[i].sinal_base != 0
                 and bars[i].at.date().isoformat() in included]
    entry_map, counts = {}, {
        "sinais_base_f0": len(decisions),
        "aceitas": 0, "rejeitadas_economicas": 0,
        "indisponiveis_mascaradas_dois_bracos": 0, "fora_universo": 0}
    por_motivo = {}
    for i, d in decisions:
        por_motivo[d.reason] = por_motivo.get(d.reason, 0) + 1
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

    extra = source_hashes_extra or {}
    config = _c1_config(manifest.contract, expected_minutes_per_session,
                        price_sha256=extra.get("price_tsv_sha256"),
                        signal_sha256=extra.get("signal_tsv_sha256"))
    policy = _c1_policy()
    source_hashes = {"aggression_sha256": actual_sha,
                     "bars_sha256": actual_bars_sha, **extra}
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
    daily = _daily(bars, reports, included_sessions=included)
    for arm, label in ((controle, "common_control"),
                       (tratamento, "quality_v1")):
        arm["daily_net_brl"] = {row["session"]: row[label]["net_brl"]
                                for row in daily}
    return {
        "mode": "PAPER_RESEARCH_ONLY",
        "experiment_id": EXPERIMENT_ID,
        "candidate_id": quality_config.candidate_id,
        "contract": manifest.contract,
        "sessions": included,
        "excluded_sessions": excluded,
        "excluded_reasons": {s: (meta.get(s) or {}).get("reasons", [])
                             for s in excluded},
        "experiment_fingerprint": fingerprint,
        "config_fingerprints": {
            "driver": config.fingerprint(policy),
            "quality": quality_config.fingerprint(),
            "experiment": fingerprint},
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
        "opportunities": {**counts, "por_motivo": por_motivo},
        # sem decisoes individuais no relatorio (7685470087/7685547653)
        "common_control": controle,
        "quality_v1": tratamento,
        "controle": controle,
        "tratamento": tratamento,
        "paired_session_delta_brl": {
            row["session"]: row["paired_session_delta_brl"] for row in daily},
        "delta_net_brl": str(Decimal(tratamento["net_brl"])
                             - Decimal(controle["net_brl"])),
        "daily": daily,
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


# ------------------------------------------------- adaptador CLI TSV
# Caminho real (7685547653): --prices/--signals/--aggression/--manifest.
# expected_minutes=286 IMUTAVEL aqui (sem arg de CLI nem campo de
# manifesto que reduza); fixtures internas usam run_experiment direto.
# Hashes independentes dos tres arquivos conferidos antes do ensaio:
# F0/elegibilidade adulterados mudam o hash do painel de sinais e
# abortam. Broker original exigido incondicionalmente neste caminho.
MANIFEST_TIMEZONE = "America/Sao_Paulo"
MANIFEST_TIMESTAMP_SEMANTICS = "bar_open"
MANIFEST_AGGRESSION_UNIT = "contracts"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _manifest_field(manifest: dict, name: str):
    value = manifest.get(name)
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValueError(f"manifesto_campo_ausente:{name}")
    return value


def _validate_tsv_manifest(manifest: dict) -> dict:
    if not isinstance(manifest, dict):
        raise ValueError("manifesto_invalido")
    # 286 imutavel: manifesto nao pode reduzir (nem declarar outro valor)
    for key in ("expected_minutes_per_session", "expected_minutes"):
        if key in manifest and manifest[key] != EXPECTED_MINUTES_DEFAULT:
            raise ValueError(
                f"expected_minutes_imutavel_286:{key}={manifest[key]!r}")
    contract = _manifest_field(manifest, "contract")
    if not isinstance(contract, str) or not re.fullmatch(
            r"WIN[A-Z]\d{2}", contract):
        raise ValueError(f"manifesto_contrato_win_explicito_invalido:{contract!r}")
    if _manifest_field(manifest, "asset") != "WIN":
        raise ValueError("manifesto_asset_deve_ser_WIN")
    if _manifest_field(manifest, "timezone") != MANIFEST_TIMEZONE:
        raise ValueError("manifesto_timezone_divergente")
    if _manifest_field(manifest, "timestamp_semantics") != \
            MANIFEST_TIMESTAMP_SEMANTICS:
        raise ValueError("manifesto_timestamp_semantics_divergente")
    if _manifest_field(manifest, "aggression_unit") != \
            MANIFEST_AGGRESSION_UNIT:
        raise ValueError("manifesto_aggression_unit_divergente")
    _manifest_field(manifest, "source")
    _manifest_field(manifest, "authorized_use_ref")
    sessions = _manifest_field(manifest, "sessions")
    if not isinstance(sessions, list) or not sessions or any(
            not isinstance(s, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s)
            for s in sessions):
        raise ValueError("manifesto_sessoes_invalidas")
    hashes = {}
    for name in ("price_sha256", "signal_sha256", "aggression_sha256"):
        value = str(_manifest_field(manifest, name)).strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", value):
            raise ValueError(f"manifesto_hash_invalido:{name}")
        hashes[name] = value
    return {"contract": contract, "sessions": list(sessions), **hashes}


def _parse_aggression_panel(data: bytes) -> dict:
    """Date\\tAggBuy\\tAggSell por M1 fechado; ausente/zero=indisponivel."""
    text = data.decode("utf-8-sig")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        raise ValueError("painel_agressao_sem_linhas_de_dados")
    header = tuple(c.strip() for c in lines[0].split("\t"))
    if header != ("Date", "AggBuy", "AggSell"):
        raise ValueError(f"cabecalho_agressao_invalido:{header!r}")
    out = {}
    for line in lines[1:]:
        parts = tuple(c.strip() for c in line.split("\t"))
        if parts == header:
            continue
        if len(parts) != 3:
            raise ValueError(f"linha_agressao_sem_3_colunas:{line!r}")
        at = _parse_ts(parts[0], "%m/%d/%Y %H:%M")
        if at in out:
            raise ValueError(f"timestamp_duplicado_agressao:{at.isoformat()}")
        values = []
        for raw in parts[1:3]:
            if raw in ("", "null", "None", "-"):
                values.append(None)
                continue
            try:
                value = float(raw.replace(",", "."))
            except ValueError:
                raise ValueError(f"agressao_invalida:{raw!r}") from None
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"agressao_invalida:{raw!r}")
            values.append(value)
        out[at] = tuple(values)
    return out


def run_tsv_experiment(price_data: bytes, signal_data: bytes,
                       aggression_data: bytes, manifest: dict) -> dict:
    """CLI real: hashes dos 3 arquivos, 286 fixo, broker original.

    Bloqueia ausencia de cobertura comum e falha de conciliacao.
    """
    spec = _validate_tsv_manifest(manifest)
    actual = {"price_sha256": _sha256_bytes(bytes(price_data)),
              "signal_sha256": _sha256_bytes(bytes(signal_data)),
              "aggression_sha256": _sha256_bytes(bytes(aggression_data))}
    for name, obtained in actual.items():
        if spec[name] != obtained:
            raise ValueError(
                f"manifest_divergente:{name}:esperado={spec[name]}"
                f":obtido={obtained}")
    policy = _c1_policy()
    config = _c1_config(spec["contract"], EXPECTED_MINUTES_DEFAULT,
                        price_sha256=spec["price_sha256"],
                        signal_sha256=spec["signal_sha256"])
    # session_meta original do driver + hashes verificados por ele;
    # F0/elegibilidade vem do painel, nao sao reconstruidos aqui.
    dataset = parse_tsv_panels(price_data, signal_data, config=config,
                               policy=policy)
    if not dataset.manifest_verified:
        raise ValueError("manifest_tsv_nao_verificado")
    aggression = _parse_aggression_panel(bytes(aggression_data))

    _, price_rows, _ = _parse_panel(bytes(price_data), "precos")
    _, signal_rows, _ = _parse_panel(bytes(signal_data), "sinais")
    signals = {}
    for parts in signal_rows:
        at = _parse_ts(parts[0], "%m/%d/%Y %H:%M")
        signals[at] = {"F0": _parse_signal(parts[1], "."),
                       "eligible": _parse_eligible(parts[4])}
    bars = []
    for parts in price_rows:
        at = _parse_ts(parts[0], "%m/%d/%Y %H:%M")
        o, h, l, c = (_parse_price_ticks(p, "WIN", ".") for p in parts[1:5])
        sig = signals.get(at)
        buy, sell = aggression.get(at, (None, None))
        bars.append(Bar(
            at=at, open_ticks=o, high_ticks=h, low_ticks=l, close_ticks=c,
            agressao_compra=buy, agressao_venda=sell,
            sinal_base=sig["F0"] if sig else 0,
            elegivel=sig["eligible"] if sig else False))
    bars.sort(key=lambda b: b.at)
    # sessoes de avaliacao atestadas: sessao fora do manifesto aborta
    present = {b.at.date().isoformat() for b in bars}
    if present != set(spec["sessions"]):
        raise ValueError(
            f"manifesto_sessoes_divergentes:esperadas={sorted(spec['sessions'])}"
            f":presentes={sorted(present)}")
    agg_manifest = AggressionManifest(
        contract=spec["contract"], unit=AGGRESSION_UNIT, clock=AGGRESSION_CLOCK,
        sha256=aggression_sha256(bars), source=str(manifest["source"]))
    report = run_experiment(
        bars, agg_manifest,
        expected_minutes_per_session=EXPECTED_MINUTES_DEFAULT,
        require_original_broker=True,  # incondicional no caminho real
        session_meta=dataset.session_meta,
        source_hashes_extra={
            "price_tsv_sha256": actual["price_sha256"],
            "signal_tsv_sha256": actual["signal_sha256"],
            "aggression_tsv_sha256": actual["aggression_sha256"]})
    common = report["cobertura_comum"]
    if common["aceitas"] + common["rejeitadas_economicas"] == 0:
        raise ValueError("sem_cobertura_comum_bloqueado")
    for label in ("common_control", "quality_v1"):
        if not report[label]["reconciled"]:
            raise ValueError(f"conciliacao_falhou:{label}")
    report["manifest"] = {**report["manifest"],
                          "asset": "WIN", "timezone": MANIFEST_TIMEZONE,
                          "timestamp_semantics": MANIFEST_TIMESTAMP_SEMANTICS,
                          "aggression_unit": MANIFEST_AGGRESSION_UNIT,
                          "authorized_use_ref": manifest["authorized_use_ref"],
                          "sessions": spec["sessions"]}
    return report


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
        for arm in ("common_control", "quality_v1"):
            self.assertEqual(r[arm]["orders_accepted"], 0, arm)
            self.assertFalse(r[arm]["success"], arm)
            self.assertEqual(r[arm]["excluded_sessions"], ["2026-12-11"], arm)
        # excluida fora de daily/oportunidades/sessions (7685547653)
        self.assertEqual(r["daily"], [])
        self.assertEqual(r["sessions"], [])
        self.assertEqual(r["excluded_sessions"], ["2026-12-11"])
        self.assertEqual(r["opportunities"]["sinais_base_f0"], 0)
        self.assertEqual(r["paired_session_delta_brl"], {})
        self.assertNotIn("decisoes", r)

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
        self.assertEqual(r1["opportunities"], r2["opportunities"])
        self.assertEqual(r1["quality_v1"]["net_brl"],
                         r2["quality_v1"]["net_brl"])

    def test_barras_duplicadas_rejeitadas(self):
        bars = _serie()
        with self.assertRaisesRegex(ValueError, "duplicadas"):
            run_experiment(bars + [bars[-1]], _manifest(bars + [bars[-1]]),
                           expected_minutes_per_session=len(bars))

    def test_short_aceito_e_stop_alvo_tempo(self):
        # short: preco caindo, agressao vendedora, sinal -1
        bars, preco = [], 34000
        for m in range(12):
            kw = {"buy": 200.0, "sell": 800.0, "side": -1} if m == 3 else \
                {"buy": 200.0, "sell": 800.0}
            bars.append(_bar(m, preco, preco - 4, **kw))
            preco -= 4
        r = self.run_exp(bars)
        self.assertEqual(r["opportunities"]["aceitas"], 1)
        self.assertEqual(r["quality_v1"]["trades"], 1)
        # alvo: salto de +25 ticks apos a entrada fecha no alvo
        alvo = _serie()
        for i in range(5, 12):
            b = alvo[i]
            alvo[i] = replace(b, open_ticks=b.open_ticks + 25,
                              high_ticks=b.high_ticks + 25,
                              low_ticks=b.low_ticks + 25,
                              close_ticks=b.close_ticks + 25)
        r = self.run_exp(alvo)
        self.assertEqual(r["quality_v1"]["trades"], 1)
        self.assertGreater(Decimal(r["quality_v1"]["net_brl"]), 0)
        # stop: queda de -15 ticks apos a entrada fecha no stop
        stop = _serie()
        for i in range(5, 12):
            b = stop[i]
            stop[i] = replace(b, open_ticks=b.open_ticks - 15,
                              high_ticks=b.high_ticks - 15,
                              low_ticks=b.low_ticks - 15,
                              close_ticks=b.close_ticks - 15)
        r = self.run_exp(stop)
        self.assertEqual(r["quality_v1"]["trades"], 1)
        self.assertLess(Decimal(r["quality_v1"]["net_brl"]), 0)

    def _tsv_fixture(self, minutes=286, f0_at=10):
        """Fixture 286 aberturas 09:15-14:00 + manifesto com hashes."""
        start = datetime(2026, 12, 14, 9, 15)
        price_lines = ["Date\tOpen\tHigh\tLow\tClose"]
        signal_lines = ["Date\tInd\tInd\tInd\tInd"]
        agg_lines = ["Date\tAggBuy\tAggSell"]
        for i in range(minutes):
            at = start + timedelta(minutes=i)
            stamp = at.strftime("%m/%d/%Y %H:%M")
            open_pts = (34000 + i) * 5
            price_lines.append(
                f"{stamp}\t{open_pts}.0\t{open_pts + 30}.0"
                f"\t{open_pts - 10}.0\t{open_pts + 20}.0")
            f0 = 1 if i == f0_at else 0
            signal_lines.append(f"{stamp}\t{f0}.00\t0.00\t{open_pts}.0\t1.00")
            agg_lines.append(f"{stamp}\t800\t200")
        price = ("\n".join(price_lines) + "\n").encode()
        signal = ("\n".join(signal_lines) + "\n").encode()
        agg = ("\n".join(agg_lines) + "\n").encode()
        manifest = {
            "contract": "WINZ26", "asset": "WIN",
            "timezone": "America/Sao_Paulo",
            "timestamp_semantics": "bar_open",
            "aggression_unit": "contracts", "source": "fixture-sintetica",
            "authorized_use_ref": "teste-interno",
            "sessions": ["2026-12-14"],
            "price_sha256": _sha256_bytes(price),
            "signal_sha256": _sha256_bytes(signal),
            "aggression_sha256": _sha256_bytes(agg)}
        return price, signal, agg, manifest

    def _run_tsv_fixture(self, price, signal, agg, manifest):
        # broker original e exigido no caminho real; neste checkout o
        # espelho local so e rotulado p/ a fixture (CI usa o original)
        import qf_paper_historical_driver as driver
        original = driver.BROKER_SOURCE
        driver.BROKER_SOURCE = "futures_lab.paper"
        try:
            return run_tsv_experiment(price, signal, agg, manifest)
        finally:
            driver.BROKER_SOURCE = original

    def test_tsv_286_barras_hashes_e_schema(self):
        price, signal, agg, manifest = self._tsv_fixture()
        r = self._run_tsv_fixture(price, signal, agg, manifest)
        self.assertEqual(r["mode"], "PAPER_RESEARCH_ONLY")
        self.assertEqual(r["sessions"], ["2026-12-14"])
        self.assertEqual(r["excluded_sessions"], [])
        self.assertEqual(r["expected_minutes_per_session"], 286)
        self.assertEqual(r["source_hashes"]["price_tsv_sha256"],
                         manifest["price_sha256"])
        self.assertEqual(r["source_hashes"]["signal_tsv_sha256"],
                         manifest["signal_sha256"])
        self.assertEqual(r["source_hashes"]["aggression_tsv_sha256"],
                         manifest["aggression_sha256"])
        self.assertEqual(r["opportunities"]["aceitas"], 1)
        for arm in ("common_control", "quality_v1"):
            self.assertEqual(r[arm]["trades"], 1, arm)
            self.assertIn("daily_net_brl", r[arm])
            self.assertIn("stress_extra_1_tick_brl", r[arm])
            self.assertIn("stress_extra_2_ticks_brl", r[arm])
        self.assertEqual(len(r["daily"]), 1)
        self.assertEqual(r["paired_session_delta_brl"], {"2026-12-14": "0.00"})
        self.assertNotIn("decisoes", r)

    def test_tsv_f0_adulterado_e_286_imutavel(self):
        price, signal, agg, manifest = self._tsv_fixture()
        adulterado = signal.replace(b"\t1.00\t0.00\t", b"\t-1.00\t0.00\t", 1)
        self.assertNotEqual(adulterado, signal)
        with self.assertRaisesRegex(ValueError, "manifest_divergente:signal"):
            self._run_tsv_fixture(price, adulterado, agg, manifest)
        reduzido = {**manifest, "expected_minutes_per_session": 12}
        with self.assertRaisesRegex(ValueError, "expected_minutes_imutavel_286"):
            self._run_tsv_fixture(price, signal, agg, reduzido)
        sem_contrato = {**manifest, "contract": "WIN"}
        with self.assertRaisesRegex(ValueError, "contrato_win_explicito"):
            self._run_tsv_fixture(price, signal, agg, sem_contrato)

    def test_tsv_sessao_incompleta_bloqueia_sem_cobertura(self):
        # 285 aberturas: sessao excluida -> sem oportunidade comum -> bloqueia
        price, signal, agg, manifest = self._tsv_fixture(minutes=285)
        with self.assertRaisesRegex(ValueError, "sem_cobertura_comum"):
            self._run_tsv_fixture(price, signal, agg, manifest)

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
                        help="CI self-test: falha se futures_lab.paper "
                             "nao for o broker (execucao TSV ja exige "
                             "incondicionalmente)")
    # caminho real: expected_minutes=286 imutavel, sem arg para reduzir
    parser.add_argument("--prices", help="TSV precos Date/Open/High/Low/Close")
    parser.add_argument("--signals", help="TSV sinais Date/F0/F3/Open/elegivel")
    parser.add_argument("--aggression", help="TSV agressao Date/AggBuy/AggSell")
    parser.add_argument("--manifest", help="JSON manifesto com hashes/sessoes")
    parser.add_argument("--input-json",
                        help="fixture interna JSON {manifest, bars} "
                             "(286 imutavel tambem aqui)")
    args = parser.parse_args()
    tsv_args = [args.prices, args.signals, args.aggression, args.manifest]
    if args.self_test:
        self_test(require_original_broker=args.require_original_broker)
    elif any(tsv_args):
        if not all(tsv_args):
            parser.error("--prices/--signals/--aggression/--manifest "
                         "sao obrigatorios juntos")
        report = run_tsv_experiment(
            Path(args.prices).read_bytes(), Path(args.signals).read_bytes(),
            Path(args.aggression).read_bytes(),
            json.loads(Path(args.manifest).read_text(encoding="utf-8")))
        print(json.dumps(report, indent=2, ensure_ascii=False))
    elif args.input_json:
        payload = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
        if payload.get("expected_minutes_per_session",
                       EXPECTED_MINUTES_DEFAULT) != EXPECTED_MINUTES_DEFAULT:
            raise SystemExit("expected_minutes_imutavel_286")
        bars, manifest, _ = _bars_from_json(payload)
        report = run_experiment(
            bars, manifest,
            expected_minutes_per_session=EXPECTED_MINUTES_DEFAULT,
            require_original_broker=True)
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        parser.print_help()
