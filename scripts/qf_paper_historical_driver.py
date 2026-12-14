#!/usr/bin/env python3
"""Driver de ensaio historico paper (issue #3, auditorias 7681755023,
7682441556/7683038974/7683075398).

Somente simulacao, sem ordens reais. Correcoes desta revisao:

1. Adaptador TSV QF019: painel de precos Date/Open/High/Low/Close e
   painel de sinais Date + 4 colunas interpretadas POR POSICAO
   (F0, F3, Open, elegibilidade) — nomes de cabecalho do painel de
   sinais nao sao confiaveis (repetidos na exportacao). Hash SHA-256
   dos dois arquivos e do payload de cada decisao. Sinal vem da barra
   FECHADA (timestamp de abertura T, fechamento T+1min) e a entrada e
   na ABERTURA da barra SEGUINTE (T+1), sem lookahead: sem barra
   seguinte consecutiva na mesma sessao, nao ha entrada. Preco de
   on_tick/roll e somente o do evento atual (contrato+minuto
   contemporaneos); nunca um last_price velho de outro minuto/contrato
   (stale) — posicao sem preco contemporaneo nao fecha e o fato e
   reportado.
2. Roll de sessao so avanca current_session se tiver sucesso; falha
   mantem a sessao anterior, bloqueia entradas e e tentado de novo no
   proximo evento da nova sessao com o preco contemporaneo dele.
3. reconciled e so contabil (liquido = bruto - custos; saldo; caixa
   do broker; config intacta; fill IDs unicos). Elegibilidade e
   cobertura sao reportadas a parte (eligible/coverage_ok por sessao
   e no topo): sessao incompleta/excluida nao vira sucesso nem
   reconciled falso. success exige reconciled + coverage_ok +
   eligible + sem falha de roll + sem sessao excluida.
4. Fingerprint inclui a configuracao congelada, a Policy COMPLETA
   (todos os campos, nao so a versao), o hash do codigo
   (driver+gate+integracao) e a fonte do broker.
5. Fill IDs (entrada hist-entry-N, stop/alvo/prazo/roll automaticos
   com sequencia da integracao) tem unicidade verificada e reportada.
6. --require-original-broker falha se o broker for o espelho local;
   broker_source/broker_original constam do relatorio.
7. Manifest esperado verificado (nao so calculado): hashes esperados
   dos TSVs na config/CLI (--manifest-qf019 fixa os do QF019 auditado);
   divergencia ou ausencia quando exigido aborta antes do ensaio.
8. Payload causal da decisao NAO inclui HLC da barra de entrada (futuro
   em relacao a abertura): so Date+Open dela; barra do sinal ja fechou.
9. Cobertura = 286 aberturas 09:15-14:00 INCLUSIVE (285 sem 14:00 nao
   basta); sinais anteriores a 09:15 nao geram entrada.
10. success falha (com success_reasons) se houver posicao terminal
    aberta, falha de tick/roll, preco contemporaneo ausente, entrada
    tentada/fill fora da janela/pregao ou qualquer sessao excluida —
    mesmo com reconciled=true. Ensaio identificado QF-paper-stop,
    distinto do baseline temporal QF019.
11. Elegibilidade binaria decimal da exportacao Profit: "0.00"/"1.00"
    (e "0"/"1", "0.0"/"1.0") sao os booleanos previstos; valor
    fracionario (0.50, 1.01, 2.00) continua elegibilidade_invalida.
12. Adaptador TSV filtra sinal fora da janela de entrada ANTES de
    emitir evento/plano: so anexa entrada se a barra do sinal e
    >= entry_start (09:15) e a abertura de entrada (T+1) e
    <= entry_end (13:55). Filtrados sao contados a parte
    (signals_filtered_outside_entry_window), nao viram tentativa nem
    rejeicao; a trava defensiva entrada_fora_janela_entrada do driver
    generico permanece (sem relaxar).
13. Politica versionada qf-paper-stop-v2/qf-policy-v2: custo WIN
    R$0,51 por contrato, ida e volta (cost_brl, cobrado uma vez no
    fechamento), com derrapagem separada de 1 tick por perna
    (slippage_ticks, ja no preco do fill, sem dupla contagem).
    Requer gate com MIN_COST_BRL WIN = 0.51.

Fill sintetico/historico nao e execucao de mercado. Preco do evento
TSV e o Open da barra (instante de abertura): stop/alvo/prazo sao
avaliados nas aberturas, sem presumir ordem intrabarra de High/Low.
"""
import argparse
import hashlib
import json
import os
import re
import unittest
from collections import Counter
from dataclasses import dataclass, FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from qf_paper_gate import Policy, SP_TZ, TICKS, TradePlan
from qf_paper_integration import BROKER_SOURCE, IntegratedPaperBroker, IngestionVerifier

_CODE_FILES = {
    "driver": "qf_paper_historical_driver.py",
    "gate": "qf_paper_gate.py",
    "integration": "qf_paper_integration.py",
}
_BLOCK_REASONS = ("roll_sessao_pendente", "sessao_excluida_cobertura_incompleta",
                  "sinal_inelegivel", "sinal_sem_barra_seguinte_consecutiva",
                  "dados_futuros_ou_velhos", "sinal_antes_janela_entrada",
                  "entrada_fora_janela_entrada")
# Manifest QF019 auditado (7682441556): conferir, nao presumir.
QF019_PRICE_SHA256 = "a1185ad58b5fd0a7fbc621cbe3d5772b460e55192a7817d7be0ad4616a811bc9"
QF019_SIGNAL_SHA256 = "f22ee3c2f54678898f3c70d64d7356e7324f90b3492418247a6ae160883db2e1"


def _verify_manifest(expected, actual, kind):
    """Hash esperado ausente = nao exigido; presente tem de conferir."""
    if expected is None:
        return False
    exp = str(expected).strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", exp):
        raise ValueError(f"manifest_esperado_invalido:{kind}")
    if exp != actual:
        raise ValueError(
            f"manifest_divergente:{kind}:esperado={exp}:obtido={actual}")
    return True


def code_hashes():
    """SHA-256 do codigo executado (driver+gate+integracao)."""
    here = Path(__file__).resolve().parent
    out = {}
    for name, filename in _CODE_FILES.items():
        path = here / filename
        if not path.is_file():
            raise FileNotFoundError(f"codigo_ausente_para_hash:{filename}")
        out[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def _policy_dict(policy):
    return {
        "version": policy.version,
        "max_daily_loss_brl": str(policy.max_daily_loss_brl),
        "max_open_risk_brl": str(policy.max_open_risk_brl),
        "max_trades_per_session": policy.max_trades_per_session,
        "max_quantity": policy.max_quantity,
        "entry_start": policy.entry_start.isoformat(),
        "entry_end": policy.entry_end.isoformat(),
        "max_data_age_seconds": policy.max_data_age_seconds,
        "verdict_ttl_seconds": policy.verdict_ttl_seconds,
        "flat_by": policy.flat_by.isoformat(),
    }


def _require_original_broker(required):
    if required and BROKER_SOURCE != "futures_lab.paper":
        raise RuntimeError(
            f"broker_original_exigido_mas_fonte_e_{BROKER_SOURCE}")


def _fill_id_uniqueness(fills):
    ids = [f["fill_id"] if isinstance(f, dict) else f.fill_id for f in fills]
    duplicates = sorted(i for i, n in Counter(ids).items() if n > 1)
    return {"fill_ids_unique": not duplicates, "duplicate_fill_ids": duplicates}


@dataclass(frozen=True)
class FrozenConfig:
    """Parametros do ensaio. Congelados: mudar = novo ensaio."""
    asset: str = "WIN"
    contract: str = "WINZ26"
    quantity: int = 1
    stop_offset_ticks: int = 10
    target_offset_ticks: int = 20
    max_hold_minutes: int = 3
    # politica v2 (7684127868): WIN R$0,51/contrato ida e volta;
    # derrapagem separada, 1 tick por perna, ja no preco do fill
    cost_brl: Decimal = Decimal("0.51")
    slippage_ticks: int = 1
    config_version: str = "qf-paper-stop-v2"
    experiment_id: str = "QF-paper-stop"  # distinto do baseline QF019
    policy_version: str = "qf-policy-v2"
    initial_cash_brl: Decimal = Decimal("10000")
    source: str = "profit-export"
    authorized_use_ref: str = "uso-pesquisa-titular"
    plan_valid_minutes: int = 5
    # coluna do painel de sinais que decide a entrada (por posicao)
    signal_column: str = "F3"
    # aberturas esperadas na janela [entry_start, flat_by] INCLUSIVE
    # por sessao; None deriva da policy: 09:15-14:00 inclusive = 286
    # (285 sem a abertura das 14:00 nao basta, 7682441556).
    expected_minutes_per_session: int = None
    # manifest esperado dos TSVs: se fixado, divergencia aborta
    expected_price_sha256: str = None
    expected_signal_sha256: str = None

    def fingerprint(self, policy=None):
        """Config + Policy completa + hash do codigo + fonte do broker."""
        policy = policy or Policy(version=self.policy_version)
        canon = {
            "config": {k: (None if v is None else str(v))
                       for k, v in sorted(self.__dict__.items())},
            "policy": _policy_dict(policy),
            "code_hashes": code_hashes(),
            "broker_source": BROKER_SOURCE,
        }
        return hashlib.sha256(json.dumps(
            canon, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class HistoricalEvent:
    at: datetime                 # tz-aware; sessao = data SP
    price_ticks: int             # preco contemporaneo observado (ticks)
    side: int = 0                # entrada decidida: +1/-1/0 sem ordem
    contract: str = None         # default: config.contract
    eligible: bool = None        # elegibilidade do sinal/minuto; False bloqueia
    signal_at: datetime = None   # abertura da barra fechada do sinal
    data_timestamp: datetime = None  # quando o dado ficou disponivel
    payload: bytes = None        # payload bruto da decisao (hash na ingestao)


# ---------------------------------------------------------------- TSV
@dataclass(frozen=True)
class TsvDataset:
    events: tuple
    price_sha256: str
    signal_sha256: str
    price_header: tuple
    signal_header: tuple
    session_meta: dict           # sessao -> cobertura/elegibilidade/exclusao
    stats: dict
    manifest_verified: bool = False


def _parse_ts(raw, date_format):
    text = raw.strip()
    dt = None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        for fmt in (date_format, "%m/%d/%Y %H:%M", "%d/%m/%Y %H:%M",
                    "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"):
            try:
                dt = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
    if dt is None:
        raise ValueError(f"timestamp_invalido:{raw!r}")
    local = dt.astimezone(SP_TZ) if dt.tzinfo is not None \
        else dt.replace(tzinfo=SP_TZ)
    if local.second or local.microsecond:
        raise ValueError("timestamp_fora_da_grade_de_minuto")
    return local


def _parse_price_ticks(raw, asset, decimal):
    text = raw.strip()
    other = "," if decimal == "." else "."
    if other in text or not re.fullmatch(
            r"[+-]?\d+(?:" + re.escape(decimal) + r"\d+)?", text):
        raise ValueError(f"preco_invalido:{raw!r}")
    value = Decimal(text.replace(decimal, "."))
    tick_points = TICKS[asset][0]
    if not value.is_finite() or value <= 0 or value % tick_points != 0:
        raise ValueError(f"preco_fora_da_grade_ou_nao_positivo:{raw!r}")
    return int(value / tick_points)


def _parse_signal(raw, decimal):
    text = raw.strip().replace(decimal, ".")
    if not re.fullmatch(r"[+-]?\d+(?:\.0+)?", text):
        raise ValueError(f"sinal_invalido:{raw!r}")
    value = int(Decimal(text))
    if value not in (-1, 0, 1):
        raise ValueError(f"sinal_fora_de_-1_0_1:{raw!r}")
    return value


def _parse_eligible(raw):
    """Binario da exportacao: 0/1, 0.0/1.0, 0.00/1.00 (zeros a direita).

    Fracionario de verdade (0.50, 1.01, 2.00) nao e booleano: rejeita.
    """
    text = raw.strip().lower()
    if re.fullmatch(r"1(?:[.,]0+)?", text) or text in (
            "true", "sim", "yes", "eligible", "elegivel", "elegível"):
        return True
    if re.fullmatch(r"0(?:[.,]0+)?", text) or text in (
            "false", "nao", "não", "no",
            "ineligible", "inelegivel", "inelegível"):
        return False
    raise ValueError(f"elegibilidade_invalida:{raw!r}")


def _parse_panel(data, kind):
    text = data.decode("utf-8-sig") if isinstance(data, (bytes, bytearray)) else data
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        raise ValueError(f"painel_{kind}_sem_linhas_de_dados")
    header = tuple(c.strip() for c in lines[0].split("\t"))
    if len(header) != 5 or header[0] != "Date":
        raise ValueError(f"cabecalho_{kind}_invalido:{header!r}")
    if kind == "precos" and header != ("Date", "Open", "High", "Low", "Close"):
        raise ValueError(f"cabecalho_precos_divergente:{header!r}")
    rows, repeated = [], 0
    for line in lines[1:]:
        parts = tuple(c.strip() for c in line.split("\t"))
        if parts == header:      # cabecalho repetido da exportacao
            repeated += 1
            continue
        if len(parts) != 5:
            raise ValueError(f"linha_{kind}_sem_5_colunas:{line!r}")
        rows.append(parts)
    return header, rows, repeated


def parse_tsv_panels(price_data, signal_data, config=FrozenConfig(),
                     policy=None, date_format="%m/%d/%Y %H:%M", decimal="."):
    """Painéis TSV -> eventos sem lookahead + cobertura por sessao.

    Sinal da barra fechada T (coluna config.signal_column, por posicao)
    vira entrada na abertura de T+1min, mesma sessao, com o Open de
    T+1. Sessao com cobertura incompleta na janela (minuto faltante,
    preco sem sinal, sinal sem preco, Open divergente entre paineis,
    lacuna no span) e marcada excluida: entradas nela sao bloqueadas.
    """
    if config.signal_column not in ("F0", "F3"):
        raise ValueError("signal_column_deve_ser_F0_ou_F3")
    if config.asset not in TICKS:
        raise ValueError("asset_invalido")
    policy = policy or Policy(version=config.policy_version)
    price_bytes = bytes(price_data) if isinstance(price_data, (bytes, bytearray)) \
        else str(price_data).encode()
    signal_bytes = bytes(signal_data) if isinstance(signal_data, (bytes, bytearray)) \
        else str(signal_data).encode()
    price_sha = hashlib.sha256(price_bytes).hexdigest()
    signal_sha = hashlib.sha256(signal_bytes).hexdigest()
    _checks = [_verify_manifest(config.expected_price_sha256, price_sha, "precos"),
               _verify_manifest(config.expected_signal_sha256, signal_sha, "sinais")]
    manifest_verified = any(_checks) and all(
        c for c, exp in zip(_checks, (config.expected_price_sha256,
                                      config.expected_signal_sha256))
        if exp is not None)
    price_header, price_rows, price_repeated = _parse_panel(price_bytes, "precos")
    signal_header, signal_rows, signal_repeated = _parse_panel(signal_bytes, "sinais")

    prices = {}
    for parts in price_rows:
        at = _parse_ts(parts[0], date_format)
        if at in prices:
            raise ValueError(f"timestamp_duplicado_precos:{at.isoformat()}")
        o, h, l, c = (_parse_price_ticks(p, config.asset, decimal)
                      for p in parts[1:5])
        if h < max(o, c) or l > min(o, c):
            raise ValueError(f"ohlc_invalido:{at.isoformat()}")
        prices[at] = {"open": o, "high": h, "low": l, "close": c, "raw": parts}
    signals = {}
    for parts in signal_rows:
        at = _parse_ts(parts[0], date_format)
        if at in signals:
            raise ValueError(f"timestamp_duplicado_sinais:{at.isoformat()}")
        # por posicao: Date, F0, F3, Open, elegibilidade
        signals[at] = {
            "F0": _parse_signal(parts[1], decimal),
            "F3": _parse_signal(parts[2], decimal),
            "open": _parse_price_ticks(parts[3], config.asset, decimal),
            "eligible": _parse_eligible(parts[4]), "raw": parts}
    for at, sig in signals.items():
        sig["open_mismatch"] = at in prices and sig["open"] != prices[at]["open"]
        if sig["open_mismatch"]:
            sig["eligible"] = False

    expected = config.expected_minutes_per_session
    if expected is None:
        expected = int((datetime.combine(datetime(2000, 1, 1), policy.flat_by)
                        - datetime.combine(datetime(2000, 1, 1),
                                           policy.entry_start)).total_seconds() // 60) + 1
    if type(expected) is not int or expected <= 0:
        raise ValueError("expected_minutes_per_session_invalido")

    def in_window(at):
        # aberturas 09:15..14:00 inclusive (286), nao [09:15,14:00)
        return policy.entry_start <= at.time() <= policy.flat_by

    sessions = sorted({at.date().isoformat() for at in prices}
                      | {at.date().isoformat() for at in signals})
    session_meta = {}
    for session in sessions:
        joined = sorted(at for at in prices
                        if at in signals and at.date().isoformat() == session)
        joined_win = [at for at in joined if in_window(at)]
        price_only = [at for at in prices if at not in signals
                      and at.date().isoformat() == session and in_window(at)]
        signal_only = [at for at in signals if at not in prices
                       and at.date().isoformat() == session and in_window(at)]
        mismatches = sum(1 for at in joined if signals[at]["open_mismatch"])
        span_missing = 0
        if joined_win:
            span = int((joined_win[-1] - joined_win[0]).total_seconds() // 60) + 1
            span_missing = span - len(joined_win)
        reasons = []
        if len(joined_win) < expected:
            reasons.append("minutos_janela_abaixo_do_esperado")
        if price_only:
            reasons.append("preco_sem_sinal")
        if signal_only:
            reasons.append("sinal_sem_preco")
        if mismatches:
            reasons.append("open_divergente_entre_paineis")
        if span_missing:
            reasons.append("lacuna_no_span")
        eligible_minutes = sum(1 for at in joined_win if signals[at]["eligible"])
        coverage_ok = not reasons
        session_meta[session] = {
            "expected_minutes": expected,
            "joined_minutes_in_window": len(joined_win),
            "eligible_minutes": eligible_minutes,
            "price_only_in_window": len(price_only),
            "signal_only_in_window": len(signal_only),
            "open_mismatches": mismatches,
            "minutes_missing_in_span": span_missing,
            "coverage_ok": coverage_ok,
            "eligible": bool(coverage_ok and eligible_minutes > 0),
            "excluded": not coverage_ok,
            "reasons": reasons,
        }

    chosen = config.signal_column
    stats = {"signal_column": chosen, "price_rows": len(prices),
             "signal_rows": len(signals),
             "repeated_header_rows": price_repeated + signal_repeated,
             "joined_minutes": sum(1 for at in prices if at in signals),
             "price_only_minutes": sum(1 for at in prices if at not in signals),
             "signal_only_minutes": sum(1 for at in signals if at not in prices),
             "open_mismatches": sum(1 for s in signals.values() if s["open_mismatch"]),
             "signals_total": 0, "signals_eligible": 0, "signals_ineligible": 0,
             "signals_without_next_bar": 0, "signals_entry_attached": 0,
             "signals_before_entry_start": 0,
             "signals_after_entry_window": 0,
             "signals_filtered_outside_entry_window": 0}
    for at in sorted(signals):
        if at in prices and signals[at][chosen] != 0:
            stats["signals_total"] += 1
            stats["signals_eligible" if signals[at]["eligible"]
                  else "signals_ineligible"] += 1
            nxt = at + timedelta(minutes=1)
            if at.time() < policy.entry_start:
                stats["signals_before_entry_start"] += 1
                stats["signals_filtered_outside_entry_window"] += 1
            elif nxt.time() > policy.entry_end or nxt.date() != at.date():
                # entrada T+1 depois de entry_end: filtra antes do plano
                stats["signals_after_entry_window"] += 1
                stats["signals_filtered_outside_entry_window"] += 1
            if nxt not in prices or nxt.date() != at.date():
                stats["signals_without_next_bar"] += 1

    events = []
    for at in sorted(prices):
        side, eligible, signal_at, payload = 0, None, None, None
        sig_at = at - timedelta(minutes=1)
        sig = signals.get(sig_at)
        if sig is not None and sig_at in prices and sig_at.date() == at.date() \
                and sig[chosen] != 0 \
                and policy.entry_start <= sig_at.time() \
                and at.time() <= policy.entry_end:
            # barra do sinal fechou em `at`; entrada no Open de `at`
            side, eligible, signal_at = sig[chosen], sig["eligible"], sig_at
            payload = json.dumps({
                "price_file_sha256": price_sha, "signal_file_sha256": signal_sha,
                "signal_column": chosen, "signal_bar": list(sig["raw"]),
                "signal_price_bar": list(prices[sig_at]["raw"]),
                # causal: da barra de entrada so Date+Open (HLC e futuro)
                "entry_bar_open_only": [prices[at]["raw"][0],
                                        prices[at]["raw"][1]]},
                sort_keys=True, separators=(",", ":")).encode()
            stats["signals_entry_attached"] += 1
        elif at in signals:
            eligible = signals[at]["eligible"]
        else:
            eligible = False
        events.append(HistoricalEvent(
            at=at, price_ticks=prices[at]["open"], side=side,
            contract=config.contract, eligible=eligible,
            signal_at=signal_at, data_timestamp=at if side else None,
            payload=payload))
    return TsvDataset(events=tuple(events), price_sha256=price_sha,
                      signal_sha256=signal_sha, price_header=price_header,
                      signal_header=signal_header, session_meta=session_meta,
                      stats=stats, manifest_verified=manifest_verified)


def run_tsv(price_data, signal_data, config=FrozenConfig(), policy=None,
            require_original_broker=False, **tsv_kwargs):
    dataset = parse_tsv_panels(price_data, signal_data, config=config,
                               policy=policy, **tsv_kwargs)
    report = run_historical(
        dataset.events, config=config, policy=policy,
        require_original_broker=require_original_broker,
        session_meta=dataset.session_meta,
        source_hashes={"price_tsv_sha256": dataset.price_sha256,
                       "signal_tsv_sha256": dataset.signal_sha256})
    report["manifest_verified"] = dataset.manifest_verified
    report["tsv"] = {"stats": dataset.stats,
                     "price_header": list(dataset.price_header),
                     "signal_header": list(dataset.signal_header),
                     "signal_header_interpretation":
                         "por_posicao:Date,F0,F3,Open,elegibilidade"}
    return report


# -------------------------------------------------------------- driver
def run_historical(events, config=FrozenConfig(), policy=None,
                   require_original_broker=False, session_meta=None,
                   source_hashes=None):
    """Executa o ensaio. Retorna relatorio agregado (ver docstring)."""
    _require_original_broker(require_original_broker)
    if config.signal_column not in ("F0", "F3"):
        raise ValueError("signal_column_deve_ser_F0_ou_F3")
    policy = policy or Policy(version=config.policy_version)
    if policy.version != config.policy_version:
        raise ValueError("policy_version_divergente_da_config")
    manifest_verified = False
    if config.expected_price_sha256 is not None or \
            config.expected_signal_sha256 is not None:
        hashes = source_hashes or {}
        _checks = [
            _verify_manifest(config.expected_price_sha256,
                             hashes.get("price_tsv_sha256", ""), "precos"),
            _verify_manifest(config.expected_signal_sha256,
                             hashes.get("signal_tsv_sha256", ""), "sinais")]
        manifest_verified = any(_checks) and all(
            c for c, exp in zip(_checks, (config.expected_price_sha256,
                                          config.expected_signal_sha256))
            if exp is not None)
    events = list(events)
    for prev, cur in zip(events, events[1:]):
        if cur.at < prev.at:
            raise ValueError("eventos_fora_de_ordem_cronologica")
    config_hash_before = config.fingerprint(policy)
    ingestion = IngestionVerifier({config.source})
    now = [events[0].at if events else datetime.now(SP_TZ)]
    broker = IntegratedPaperBroker(
        clock=lambda: now[0], policy=policy,
        approved_configs={config.config_version: config.policy_version},
        ingestion=ingestion, initial_cash=config.initial_cash_brl)

    coverage = {}
    orders_attempted = orders_accepted = 0
    rejections = Counter()
    session_transitions = []
    roll_failures = 0
    missing_contemporaneous = 0
    entries_attempted_outside_window = 0
    on_tick_failures = Counter()
    current_session = None
    seq = 0

    for ev in events:
        if ev.at.tzinfo is None:
            raise ValueError("evento_sem_fuso")
        contract = ev.contract or config.contract
        session = ev.at.astimezone(SP_TZ).date().isoformat()
        now[0] = ev.at
        cov = coverage.setdefault(session, {"events": 0, "minutes": set(),
                                            "minute_contracts": set(),
                                            "eligible_events": 0,
                                            "ineligible_events": 0,
                                            "unknown_eligibility_events": 0})
        cov["events"] += 1
        minute = ev.at.astimezone(SP_TZ).replace(second=0, microsecond=0)
        cov["minutes"].add(minute)
        cov["minute_contracts"].add((minute, contract))
        if ev.eligible is True:
            cov["eligible_events"] += 1
        elif ev.eligible is False:
            cov["ineligible_events"] += 1
        else:
            cov["unknown_eligibility_events"] += 1

        # Preco contemporaneo: SOMENTE o deste evento/contrato/minuto.
        current_price = {contract: ev.price_ticks}

        if current_session is None:
            current_session = session
            broker.session = session
            broker._session_floor = session
        elif session != current_session:
            # Roll obrigatorio mesmo flat; so avanca se sucesso. Falha
            # mantem current_session e bloqueia entradas (retry no
            # proximo evento, com o preco contemporaneo dele).
            flat_before = not broker.open_positions()
            results = broker.roll_session(session, current_price)
            failures = [str(r[2]) for r in results if not r[1]]
            success = not failures and broker.session == session
            session_transitions.append({
                "from": current_session, "to": session,
                "at": ev.at.isoformat(), "flat_before": flat_before,
                "success": success,
                "closed": sum(1 for r in results if r[1]),
                "failures": failures})
            if success:
                current_session = session
            else:
                roll_failures += 1

        # tempo/stop/alvo somente sobre preco contemporaneo
        for _pid, ok, info in broker.on_tick(current_price):
            if not ok:
                on_tick_failures[str(info)] += 1
                if str(info) == "preco_ausente_para_zeragem":
                    missing_contemporaneous += 1

        if ev.side in (1, -1):
            seq += 1
            orders_attempted += 1
            if not (policy.entry_start
                    <= ev.at.astimezone(SP_TZ).time() <= policy.entry_end):
                entries_attempted_outside_window += 1
            meta = (session_meta or {}).get(session) or {}
            block = None
            if session != current_session:
                block = "roll_sessao_pendente"
            elif meta.get("excluded"):
                block = "sessao_excluida_cobertura_incompleta"
            elif ev.eligible is False:
                block = "sinal_inelegivel"
            elif ev.signal_at is not None and \
                    ev.signal_at.astimezone(SP_TZ).time() < policy.entry_start:
                block = "sinal_antes_janela_entrada"
            elif not (policy.entry_start
                      <= ev.at.astimezone(SP_TZ).time() <= policy.entry_end):
                block = "entrada_fora_janela_entrada"
            elif ev.signal_at is not None and \
                    ev.at != ev.signal_at + timedelta(minutes=1):
                block = "sinal_sem_barra_seguinte_consecutiva"
            elif ev.data_timestamp is not None and (
                    ev.data_timestamp > ev.at or
                    (ev.at - ev.data_timestamp).total_seconds()
                    > policy.max_data_age_seconds):
                block = "dados_futuros_ou_velhos"
            if block:
                rejections[block] += 1
                continue
            data_timestamp = ev.data_timestamp or ev.at
            payload = json.dumps({
                "at": ev.at.isoformat(), "contract": contract,
                "price_ticks": ev.price_ticks, "side": ev.side,
                "signal_at": ev.signal_at.isoformat() if ev.signal_at else None,
                "eligible": ev.eligible, "config_fingerprint": config_hash_before,
                "event_payload_sha256": hashlib.sha256(ev.payload).hexdigest()
                if ev.payload else None,
                "source_hashes": source_hashes or {}},
                sort_keys=True, separators=(",", ":")).encode()
            evidence = ingestion.ingest(payload, config.source, data_timestamp,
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
    fill_ids = _fill_id_uniqueness(broker.fills)
    config_unchanged = config.fingerprint(policy) == config_hash_before
    # reconciled: SOMENTE contabil/ledger, sem cobertura/elegibilidade
    reconciled = bool(
        net == gross - costs
        and balance == config.initial_cash_brl + net
        and status["reconciled"] and config_unchanged
        and fill_ids["fill_ids_unique"])

    cov_report = {}
    all_sessions = sorted(set(coverage) | set(session_meta or {}))
    for session in all_sessions:
        cov = coverage.get(session)
        meta = (session_meta or {}).get(session)
        if cov and cov["minutes"]:
            minutes = sorted(cov["minutes"])
            span = int((minutes[-1] - minutes[0]).total_seconds() // 60) + 1
            missing_span = span - len(minutes)
            minutes_in_window = sum(
                1 for m in minutes if policy.entry_start <= m.time() <= policy.flat_by)
            duplicates = cov["events"] - len(cov["minute_contracts"])
            entry = {
                "events": cov["events"], "minutes_observed": len(minutes),
                "minutes_in_window": minutes_in_window,
                "minutes_missing_in_span": missing_span,
                "duplicate_minute_contracts": duplicates,
                "eligible_events": cov["eligible_events"],
                "ineligible_events": cov["ineligible_events"],
                "unknown_eligibility_events": cov["unknown_eligibility_events"],
                "first": minutes[0].isoformat(), "last": minutes[-1].isoformat()}
        else:
            entry = {"events": 0, "minutes_observed": 0, "minutes_in_window": 0,
                     "minutes_missing_in_span": 0, "duplicate_minute_contracts": 0,
                     "eligible_events": 0, "ineligible_events": 0,
                     "unknown_eligibility_events": 0, "first": None, "last": None}
            missing_span = duplicates = minutes_in_window = 0
        if meta is not None:
            entry.update({
                "expected_minutes": meta["expected_minutes"],
                "joined_minutes_in_window": meta["joined_minutes_in_window"],
                "eligible_minutes": meta["eligible_minutes"],
                "price_only_in_window": meta["price_only_in_window"],
                "signal_only_in_window": meta["signal_only_in_window"],
                "open_mismatches": meta["open_mismatches"],
                "coverage_ok": bool(meta["coverage_ok"]),
                "eligible": bool(meta["eligible"]),
                "excluded": bool(meta["excluded"]),
                "coverage_reasons": list(meta["reasons"])})
        else:
            expected = config.expected_minutes_per_session
            reasons = []
            if expected is None:
                reasons.append("sem_esperado_de_cobertura_congelado")
            elif minutes_in_window < expected:
                reasons.append("minutos_janela_abaixo_do_esperado")
            if missing_span:
                reasons.append("lacuna_no_span")
            if duplicates:
                reasons.append("minuto_contrato_duplicado")
            entry.update({
                "expected_minutes": expected,
                "span_complete": missing_span == 0 and duplicates == 0,
                "coverage_ok": not reasons,
                "eligible": bool(cov and cov["events"]
                                 and cov["unknown_eligibility_events"] == 0
                                 and cov["ineligible_events"] == 0),
                "excluded": False, "coverage_reasons": reasons})
        cov_report[session] = entry

    excluded_sessions = [s for s in all_sessions if cov_report[s]["excluded"]]
    coverage_ok = bool(all_sessions) and all(
        cov_report[s]["coverage_ok"] for s in all_sessions)
    eligible = bool(all_sessions) and all(
        cov_report[s]["eligible"] for s in all_sessions)
    open_positions = status["open_positions"]
    fills_outside_window = [
        f.fill_id for f in broker.fills
        if not (policy.entry_start <= f.at.astimezone(SP_TZ).time()
                <= (policy.entry_end if f.kind == "entry" else policy.flat_by))]
    on_tick_failure_total = sum(on_tick_failures.values())
    success_reasons = []
    if not reconciled:
        success_reasons.append("nao_reconciliado")
    if not coverage_ok:
        success_reasons.append("cobertura_incompleta")
    if not eligible:
        success_reasons.append("inelegivel")
    if excluded_sessions:
        success_reasons.append("sessoes_excluidas")
    if roll_failures:
        success_reasons.append("falhas_roll_sessao")
    if on_tick_failure_total:
        success_reasons.append("falhas_on_tick")
    if missing_contemporaneous:
        success_reasons.append("preco_contemporaneo_ausente")
    if open_positions:
        success_reasons.append("posicoes_terminais_abertas")
    if entries_attempted_outside_window:
        success_reasons.append("entradas_fora_janela")
    if fills_outside_window:
        success_reasons.append("fills_fora_janela_pregao")
    success = not success_reasons
    return {
        "mode": "PAPER_ONLY_HISTORICAL",
        "experiment_id": config.experiment_id,
        "manifest_verified": manifest_verified,
        "expected_manifest": {
            "price_tsv_sha256": config.expected_price_sha256,
            "signal_tsv_sha256": config.expected_signal_sha256},
        "config_fingerprint": config_hash_before,
        "config_unchanged": config_unchanged,
        "policy": _policy_dict(policy),
        "code_hashes": code_hashes(),
        "broker_source": status["broker_source"],
        "broker_original": BROKER_SOURCE == "futures_lab.paper",
        "require_original_broker": bool(require_original_broker),
        "source_hashes": source_hashes or {},
        "signal_column": config.signal_column,
        "cost_policy": {
            "asset": config.asset,
            "config_version": config.config_version,
            "policy_version": config.policy_version,
            "cost_brl_round_trip_per_contract": str(config.cost_brl),
            "slippage_ticks_per_leg": config.slippage_ticks,
            "slippage_separate_from_cost": True},
        "coverage": cov_report,
        "sessions": len(cov_report),
        "excluded_sessions": excluded_sessions,
        "eligible": eligible,
        "coverage_ok": coverage_ok,
        "success": success,
        "success_reasons": success_reasons,
        "terminal_open_positions": len(open_positions),
        "entries_attempted_outside_window": entries_attempted_outside_window,
        "fills_outside_window": fills_outside_window,
        "on_tick_failure_total": on_tick_failure_total,
        "final_session": current_session,
        "broker_session": status["session"],
        "session_transitions": session_transitions,
        "roll_failures": roll_failures,
        "missing_contemporaneous_price": missing_contemporaneous,
        "on_tick_failures": dict(sorted(on_tick_failures.items())),
        "orders_attempted": orders_attempted,
        "orders_accepted": orders_accepted,
        "blocked_entries": sum(rejections[r] for r in _BLOCK_REASONS),
        "rejections": dict(sorted(rejections.items())),
        "fills": [{"fill_id": f.fill_id, "position_id": f.position_id,
                   "kind": f.kind, "contract": f.contract,
                   "side": f.side, "quantity": f.quantity,
                   "price_ticks": f.price_ticks,
                   "observed_ticks": f.observed_ticks,
                   "at": f.at.isoformat(), "reason": f.reason,
                   "gross_brl": str(f.gross_brl), "cost_brl": str(f.cost_brl),
                   "net_brl": str(f.net_brl)} for f in broker.fills],
        "fill_ids_unique": fill_ids["fill_ids_unique"],
        "duplicate_fill_ids": fill_ids["duplicate_fill_ids"],
        "gross_brl": str(gross), "costs_brl": str(costs),
        "net_brl": str(net), "initial_cash_brl": str(config.initial_cash_brl),
        "final_balance_brl": str(balance),
        "broker_cash": status["broker_cash"],
        "open_positions": open_positions,
        "reconciled": reconciled,
    }


class DriverTest(unittest.TestCase):
    def setUp(self):
        self.tz = timezone(timedelta(hours=-3))

    def ev(self, day, hh, mm, price, side=0, **kw):
        return HistoricalEvent(
            at=datetime(2026, 12, day, hh, mm, tzinfo=self.tz),
            price_ticks=price, side=side, **kw)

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
        self.assertTrue(report["session_transitions"][0]["success"])
        self.assertEqual(report["orders_attempted"], 3)
        self.assertEqual(report["orders_accepted"], 2)
        self.assertEqual(sum(report["rejections"].values()), 1)
        self.assertEqual(report["coverage"]["2026-12-14"]["minutes_missing_in_span"], 2)
        self.assertEqual(len(report["fills"]), 4)  # 2 entradas + 2 saidas
        # long: entrada 34001, saida observada 34025-1=34024 -> bruto 23
        # short: entrada 34099, saida prazo observada 34100+1=34101 -> bruto -2
        # custo politica v2: R$0,51 ida/volta por operacao (derrapagem
        # separada, ja nos precos): 2 x 0,51 = 1,02
        self.assertEqual(Decimal(report["gross_brl"]), Decimal("21"))
        self.assertEqual(Decimal(report["costs_brl"]), Decimal("1.02"))
        self.assertEqual(Decimal(report["net_brl"]), Decimal("19.98"))
        self.assertEqual(Decimal(report["final_balance_brl"]), Decimal("10019.98"))
        self.assertTrue(report["reconciled"])
        self.assertEqual(report["open_positions"], {})
        # contabil != cobertura/elegibilidade: lacuna + sem esperado
        # congelado => nao e sucesso, mas reconciled continua True
        self.assertFalse(report["coverage_ok"])
        self.assertFalse(report["eligible"])
        self.assertFalse(report["success"])
        self.assertTrue(report["fill_ids_unique"])
        self.assertEqual(len({f["fill_id"] for f in report["fills"]}), 4)
        self.assertIn("broker_source", report)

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
        self.assertTrue(report["reconciled"])       # contabil
        self.assertFalse(report["coverage_ok"])     # sem cobertura provada
        self.assertFalse(report["success"])

    # -- auditoria 7681755023 -------------------------------------------
    def _tsv(self, signal_rows=None, price_rows=None):
        prices = price_rows if price_rows is not None else [
            ("12/14/2026 10:00", 170000, 170100, 170000, 170100),
            ("12/14/2026 10:01", 170050, 170100, 170050, 170050),
            ("12/14/2026 10:02", 170150, 170150, 170100, 170150),
            ("12/14/2026 10:03", 170150, 170150, 170150, 170150)]
        signals = signal_rows if signal_rows is not None else [
            ("12/14/2026 10:00", -1, 1, 170000, 1),   # F0=-1, F3=+1
            ("12/14/2026 10:01", 0, 0, 170050, 1),
            ("12/14/2026 10:02", 0, 0, 170150, 1),
            ("12/14/2026 10:03", 0, 0, 170150, 1)]
        price_tsv = "Date\tOpen\tHigh\tLow\tClose\n" + "\n".join(
            "\t".join(map(str, r)) for r in prices) + "\n"
        # cabecalho de sinais repetido/nao confiavel: vale a posicao
        signal_tsv = "Date\tqf\tqf\tqf\tqf\n" + "\n".join(
            "\t".join(map(str, r)) for r in signals) + "\n"
        return price_tsv.encode(), signal_tsv.encode()

    def test_tsv_sinal_barra_fechada_entrada_abertura_seguinte(self):
        price_data, signal_data = self._tsv()
        config = FrozenConfig(expected_minutes_per_session=4)
        report = run_tsv(price_data, signal_data, config=config)
        self.assertEqual(report["source_hashes"]["price_tsv_sha256"],
                         hashlib.sha256(price_data).hexdigest())
        self.assertEqual(report["source_hashes"]["signal_tsv_sha256"],
                         hashlib.sha256(signal_data).hexdigest())
        self.assertEqual(report["tsv"]["stats"]["signals_entry_attached"], 1)
        self.assertEqual(report["orders_accepted"], 1)
        entry, exit_ = report["fills"]
        # entrada 10:01 no Open 170050 (34010 ticks) + slippage, NAO no
        # Close 170100 da barra do sinal nem no Open dela (170000)
        self.assertIn("10:01", entry["at"])
        self.assertEqual(entry["observed_ticks"], 34010)
        self.assertEqual(entry["price_ticks"], 34011)
        self.assertEqual(entry["side"], 1)  # F3, nao F0=-1
        # alvo 34030 observado na abertura de 10:02, fill 34029
        self.assertEqual(exit_["reason"], "take_profit")
        # bruto 18 ticks = R$18; liquido 18 - 0,51 (custo v2) = 17,49
        self.assertEqual(Decimal(report["gross_brl"]), Decimal("18"))
        self.assertEqual(Decimal(report["costs_brl"]), Decimal("0.51"))
        self.assertEqual(Decimal(report["net_brl"]), Decimal("17.49"))
        self.assertTrue(report["coverage_ok"])
        self.assertTrue(report["eligible"])
        self.assertTrue(report["reconciled"])
        self.assertTrue(report["success"])
        self.assertTrue(report["fill_ids_unique"])

    def test_tsv_cobertura_incompleta_exclui_sessao_sem_sucesso(self):
        # falta a linha de sinal de 10:02: sessao incompleta/excluida
        price_data, signal_data = self._tsv(signal_rows=[
            ("12/14/2026 10:00", 0, 1, 170000, 1),
            ("12/14/2026 10:01", 0, 0, 170050, 1),
            ("12/14/2026 10:03", 0, 0, 170150, 1)])
        report = run_tsv(price_data, signal_data,
                         config=FrozenConfig(expected_minutes_per_session=4))
        cov = report["coverage"]["2026-12-14"]
        self.assertFalse(cov["coverage_ok"])
        self.assertTrue(cov["excluded"])
        self.assertEqual(report["excluded_sessions"], ["2026-12-14"])
        self.assertEqual(report["orders_accepted"], 0)
        self.assertEqual(report["rejections"].get(
            "sessao_excluida_cobertura_incompleta"), 1)
        self.assertTrue(report["reconciled"])    # contabil, sem trades
        self.assertFalse(report["coverage_ok"])
        self.assertFalse(report["eligible"])
        self.assertFalse(report["success"])

    def test_tsv_sinal_inelegivel_e_sem_barra_seguinte(self):
        price_data, signal_data = self._tsv(signal_rows=[
            ("12/14/2026 10:00", 0, 1, 170000, 0),   # inelegivel
            ("12/14/2026 10:01", 0, 0, 170050, 1),
            ("12/14/2026 10:02", 0, 0, 170150, 1),
            ("12/14/2026 10:03", 0, 1, 170150, 1)])  # sem barra seguinte
        report = run_tsv(price_data, signal_data,
                         config=FrozenConfig(expected_minutes_per_session=4))
        self.assertEqual(report["orders_accepted"], 0)
        self.assertEqual(report["rejections"].get("sinal_inelegivel"), 1)
        self.assertEqual(report["tsv"]["stats"]["signals_ineligible"], 1)
        self.assertEqual(report["tsv"]["stats"]["signals_without_next_bar"], 1)
        self.assertTrue(report["coverage_ok"])

    def test_tsv_lacuna_nao_entra_na_barra_posterior(self):
        # sinal 10:00, proximo preco so 10:02: nao entra atrasado
        price_data, signal_data = self._tsv(
            price_rows=[("12/14/2026 10:00", 170000, 170000, 170000, 170000),
                        ("12/14/2026 10:02", 170050, 170050, 170050, 170050),
                        ("12/14/2026 10:03", 170050, 170050, 170050, 170050)],
            signal_rows=[("12/14/2026 10:00", 0, 1, 170000, 1),
                         ("12/14/2026 10:02", 0, 0, 170050, 1),
                         ("12/14/2026 10:03", 0, 0, 170050, 1)])
        dataset = parse_tsv_panels(
            price_data, signal_data,
            config=FrozenConfig(expected_minutes_per_session=3))
        self.assertTrue(all(e.side == 0 for e in dataset.events))
        self.assertEqual(dataset.stats["signals_without_next_bar"], 1)
        with self.assertRaises(ValueError):  # duplicado nao passa
            parse_tsv_panels(price_data + price_data.split(b"\n", 1)[1],
                             signal_data)

    def test_sem_preco_stale_de_outro_contrato(self):
        events = [
            self.ev(14, 10, 0, 34000, side=1),                    # long WINZ26
            # 10:04: prazo vencido, mas preco e de OUTRO contrato;
            # last_price velho do WINZ26 nao pode zerar a posicao
            self.ev(14, 10, 4, 35000, contract="WING27"),
            self.ev(14, 10, 5, 34000),                            # contemporaneo
        ]
        report = run_historical(events)
        exits = [f for f in report["fills"] if f["kind"] == "exit"]
        self.assertEqual(len(exits), 1)
        self.assertIn("10:05", exits[0]["at"])
        self.assertEqual(exits[0]["reason"], "zeragem_prazo")
        self.assertGreaterEqual(report["missing_contemporaneous_price"], 1)
        self.assertEqual(report["open_positions"], {})

    def test_roll_falha_mantem_sessao_bloqueia_e_retry(self):
        events = [
            self.ev(14, 10, 0, 34000, side=1),                    # long dia 14
            # dia 15 so com preco de outro contrato: roll falha (sem
            # preco contemporaneo do WINZ26) e a entrada e bloqueada
            self.ev(15, 10, 0, 35000, side=1, contract="WING27"),
            self.ev(15, 10, 1, 34005),   # retry com preco do WINZ26: fecha
            self.ev(15, 10, 2, 34100, side=1),                    # entra dia 15
            self.ev(15, 10, 5, 34100),                            # prazo
        ]
        report = run_historical(events)
        transitions = report["session_transitions"]
        self.assertEqual(len(transitions), 2)
        self.assertFalse(transitions[0]["success"])
        self.assertTrue(transitions[0]["failures"])
        # sessao nao avancou na falha: o retry parte ainda do dia 14
        self.assertEqual(transitions[1]["from"], "2026-12-14")
        self.assertTrue(transitions[1]["success"])
        self.assertEqual(report["roll_failures"], 1)
        self.assertEqual(report["rejections"].get("roll_sessao_pendente"), 1)
        self.assertEqual(report["orders_accepted"], 2)
        self.assertEqual(report["final_session"], "2026-12-15")
        self.assertEqual(report["open_positions"], {})
        self.assertTrue(report["reconciled"])
        self.assertFalse(report["success"])


    # -- auditorias 7682441556/7683038974/7683075398 -------------------
    def test_manifest_esperado_verificado_e_divergente_aborta(self):
        price_data, signal_data = self._tsv()
        ok_cfg = FrozenConfig(
            expected_minutes_per_session=4,
            expected_price_sha256=hashlib.sha256(price_data).hexdigest(),
            expected_signal_sha256=hashlib.sha256(signal_data).hexdigest())
        report = run_tsv(price_data, signal_data, config=ok_cfg)
        self.assertTrue(report["manifest_verified"])
        self.assertTrue(report["success"])
        self.assertEqual(report["experiment_id"], "QF-paper-stop")
        bad = replace(ok_cfg, expected_price_sha256="0" * 64)
        with self.assertRaisesRegex(ValueError, "manifest_divergente:precos"):
            run_tsv(price_data, signal_data, config=bad)
        with self.assertRaisesRegex(ValueError, "manifest_esperado_invalido"):
            run_tsv(price_data, signal_data,
                    config=replace(ok_cfg, expected_signal_sha256="xyz"))
        # sem manifest fixado: nao verificado (nao alegar)
        plain = run_tsv(price_data, signal_data,
                        config=FrozenConfig(expected_minutes_per_session=4))
        self.assertFalse(plain["manifest_verified"])

    def test_payload_causal_sem_hlc_da_barra_de_entrada(self):
        # HLC da barra de entrada (10:01) com valores unicos/futuros
        price_data, signal_data = self._tsv(price_rows=[
            ("12/14/2026 10:00", 170000, 170100, 170000, 170100),
            ("12/14/2026 10:01", 170050, 179995, 160005, 175005),
            ("12/14/2026 10:02", 170150, 170150, 170100, 170150),
            ("12/14/2026 10:03", 170150, 170150, 170150, 170150)])
        dataset = parse_tsv_panels(
            price_data, signal_data,
            config=FrozenConfig(expected_minutes_per_session=4))
        entry_ev = [e for e in dataset.events if e.side != 0]
        self.assertEqual(len(entry_ev), 1)
        payload = entry_ev[0].payload.decode()
        for future in ("179995", "160005", "175005"):
            self.assertNotIn(future, payload)
        self.assertIn("entry_bar_open_only", payload)
        self.assertIn("170050", payload)  # Open contemporaneo fica

    def test_cobertura_default_286_aberturas_inclusive(self):
        # sessao completa 09:15..14:00 inclusive = 286; sem 14:00 = 285
        def build(last_minute):
            from datetime import time as _time
            rows_p, rows_s = [], []
            t = datetime(2026, 12, 14, 9, 15)
            end = datetime(2026, 12, 14, 14, 0)
            while t <= end:
                if t.time() <= last_minute:
                    stamp = t.strftime("%m/%d/%Y %H:%M")
                    rows_p.append((stamp, 170000, 170000, 170000, 170000))
                    rows_s.append((stamp, 0, 0, 170000, 1))
                t += timedelta(minutes=1)
            return self._tsv(signal_rows=rows_s, price_rows=rows_p)
        from datetime import time as _time
        price_data, signal_data = build(_time(14, 0))
        dataset = parse_tsv_panels(price_data, signal_data)
        meta = dataset.session_meta["2026-12-14"]
        self.assertEqual(meta["expected_minutes"], 286)
        self.assertEqual(meta["joined_minutes_in_window"], 286)
        self.assertTrue(meta["coverage_ok"])
        price_data, signal_data = build(_time(13, 59))
        meta = parse_tsv_panels(price_data, signal_data).session_meta["2026-12-14"]
        self.assertEqual(meta["joined_minutes_in_window"], 285)
        self.assertFalse(meta["coverage_ok"])  # 285 nao basta
        self.assertTrue(meta["excluded"])

    def test_success_falha_posicao_terminal_e_fora_janela(self):
        # posicao terminal aberta: reconciled pode ser True, success nao
        report = run_historical(
            [self.ev(14, 10, 0, 34000, side=1),
             self.ev(14, 10, 1, 34000)],
            config=FrozenConfig(expected_minutes_per_session=2))
        self.assertTrue(report["reconciled"])
        self.assertFalse(report["success"])
        self.assertIn("posicoes_terminais_abertas", report["success_reasons"])
        self.assertEqual(report["terminal_open_positions"], 1)
        # entrada tentada fora da janela (08:00) bloqueada e derruba success
        report = run_historical(
            [self.ev(14, 8, 0, 34000, side=1),
             self.ev(14, 10, 0, 34000)],
            config=FrozenConfig(expected_minutes_per_session=1))
        self.assertEqual(report["orders_accepted"], 0)
        self.assertEqual(report["rejections"].get("entrada_fora_janela_entrada"), 1)
        self.assertEqual(report["entries_attempted_outside_window"], 1)
        self.assertIn("entradas_fora_janela", report["success_reasons"])
        self.assertFalse(report["success"])
        # sinal anterior a 09:15 nao entra (barra 09:14 -> 09:15)
        price_data, signal_data = self._tsv(
            price_rows=[("12/14/2026 09:14", 170000, 170000, 170000, 170000),
                        ("12/14/2026 09:15", 170050, 170050, 170050, 170050),
                        ("12/14/2026 09:16", 170050, 170050, 170050, 170050)],
            signal_rows=[("12/14/2026 09:14", 0, 1, 170000, 1),
                         ("12/14/2026 09:15", 0, 0, 170050, 1),
                         ("12/14/2026 09:16", 0, 0, 170050, 1)])
        dataset = parse_tsv_panels(
            price_data, signal_data,
            config=FrozenConfig(expected_minutes_per_session=2))
        self.assertTrue(all(e.side == 0 for e in dataset.events))
        self.assertEqual(dataset.stats["signals_before_entry_start"], 1)

    def test_elegibilidade_binaria_decimal_e_filtro_janela_custo_051(self):
        # 0.00/1.00 da exportacao Profit sao booleanos; fracionario nao
        self.assertTrue(_parse_eligible("1.00"))
        self.assertFalse(_parse_eligible("0.00"))
        self.assertTrue(_parse_eligible("1"))
        self.assertFalse(_parse_eligible("0.0"))
        for bad in ("0.50", "1.01", "2.00", "-1.00", ""):
            with self.assertRaisesRegex(ValueError, "elegibilidade_invalida"):
                _parse_eligible(bad)
        # TSV com 1.00: sinal 13:54 entra 13:55 (ultima abertura da
        # janela); sinal 13:55 entraria 13:56 e e filtrado no
        # adaptador, antes de qualquer plano/tentativa/rejeicao
        rows = [("12/14/2026 13:53", 170000, 170000, 170000, 170000),
                ("12/14/2026 13:54", 170000, 170000, 170000, 170000),
                ("12/14/2026 13:55", 170000, 170000, 170000, 170000),
                ("12/14/2026 13:56", 170000, 170000, 170000, 170000),
                ("12/14/2026 13:57", 170000, 170000, 170000, 170000),
                ("12/14/2026 13:58", 170000, 170000, 170000, 170000)]
        sigs = [("12/14/2026 13:53", 0, 0, 170000, "1.00"),
                ("12/14/2026 13:54", 0, 1, 170000, "1.00"),
                ("12/14/2026 13:55", 0, 1, 170000, "1.00"),
                ("12/14/2026 13:56", 0, 0, 170000, "0.00"),
                ("12/14/2026 13:57", 0, 0, 170000, "0.00"),
                ("12/14/2026 13:58", 0, 0, 170000, "0.00")]
        price_data, signal_data = self._tsv(price_rows=rows, signal_rows=sigs)
        report = run_tsv(price_data, signal_data,
                         config=FrozenConfig(expected_minutes_per_session=6))
        stats = report["tsv"]["stats"]
        self.assertEqual(stats["signals_entry_attached"], 1)
        self.assertEqual(stats["signals_after_entry_window"], 1)
        self.assertEqual(stats["signals_filtered_outside_entry_window"], 1)
        self.assertEqual(report["orders_attempted"], 1)
        self.assertEqual(report["orders_accepted"], 1)
        self.assertEqual(report["entries_attempted_outside_window"], 0)
        self.assertNotIn("entrada_fora_janela_entrada", report["rejections"])
        self.assertTrue(report["success"], report["success_reasons"])
        # politica v2: custo 0,51 ida/volta, derrapagem 1 tick/perna a parte
        self.assertEqual(FrozenConfig().cost_brl, Decimal("0.51"))
        self.assertEqual(report["cost_policy"], {
            "asset": "WIN", "config_version": "qf-paper-stop-v2",
            "policy_version": "qf-policy-v2",
            "cost_brl_round_trip_per_contract": "0.51",
            "slippage_ticks_per_leg": 1, "slippage_separate_from_cost": True})
        # entrada 34001 (+1 tick), saida prazo 33999 (-1 tick): bruto -2
        self.assertEqual(Decimal(report["gross_brl"]), Decimal("-2"))
        self.assertEqual(Decimal(report["costs_brl"]), Decimal("0.51"))
        self.assertEqual(Decimal(report["net_brl"]), Decimal("-2.51"))
        # sinal antes de 09:15 tambem filtrado e contado a parte
        price_data, signal_data = self._tsv(
            price_rows=[("12/14/2026 09:14", 170000, 170000, 170000, 170000),
                        ("12/14/2026 09:15", 170000, 170000, 170000, 170000),
                        ("12/14/2026 15:00", 170000, 170000, 170000, 170000),
                        ("12/14/2026 15:01", 170000, 170000, 170000, 170000)],
            signal_rows=[("12/14/2026 09:14", 0, 1, 170000, "1.00"),
                         ("12/14/2026 09:15", 0, 0, 170000, "1.00"),
                         ("12/14/2026 15:00", 0, 1, 170000, "1.00"),
                         ("12/14/2026 15:01", 0, 0, 170000, "0.00")])
        dataset = parse_tsv_panels(
            price_data, signal_data,
            config=FrozenConfig(expected_minutes_per_session=1))
        self.assertTrue(all(e.side == 0 for e in dataset.events))
        self.assertEqual(dataset.stats["signals_before_entry_start"], 1)
        self.assertEqual(dataset.stats["signals_after_entry_window"], 1)
        self.assertEqual(
            dataset.stats["signals_filtered_outside_entry_window"], 2)

    def test_fingerprint_policy_completa_codigo_e_broker(self):
        config = FrozenConfig()
        base = config.fingerprint()
        # mesma versao, policy diferente => fingerprint diferente
        self.assertNotEqual(base, config.fingerprint(
            Policy(max_trades_per_session=9)))
        self.assertNotEqual(base, config.fingerprint(
            Policy(entry_start=Policy().entry_start.replace(hour=9, minute=30))))
        hashes = code_hashes()
        self.assertEqual(sorted(hashes), ["driver", "gate", "integration"])
        self.assertTrue(all(len(h) == 64 for h in hashes.values()))
        report = run_historical([self.ev(14, 10, 0, 34000)])
        self.assertEqual(report["code_hashes"], hashes)
        self.assertEqual(report["policy"]["max_trades_per_session"], 10)
        self.assertEqual(report["broker_source"], BROKER_SOURCE)
        self.assertEqual(report["broker_original"],
                         BROKER_SOURCE == "futures_lab.paper")
        if BROKER_SOURCE != "futures_lab.paper":
            with self.assertRaises(RuntimeError):
                run_historical([], require_original_broker=True)
            with self.assertRaises(RuntimeError):
                _require_original_broker(True)
        # unicidade de fill ID e verificada, nao presumida
        dup = _fill_id_uniqueness([{"fill_id": "auto-x"}, {"fill_id": "auto-x"}])
        self.assertFalse(dup["fill_ids_unique"])
        self.assertEqual(dup["duplicate_fill_ids"], ["auto-x"])


def self_test(require_original_broker=False):
    if require_original_broker and BROKER_SOURCE != "futures_lab.paper":
        raise SystemExit(
            f"broker original exigido, mas fonte e {BROKER_SOURCE}: "
            "futures_lab.paper nao encontrado no checkout")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DriverTest)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    print(f"qf_paper_historical_driver self-test: {result.testsRun} testes OK "
          f"(broker: {BROKER_SOURCE})")
    return result.testsRun


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--require-original-broker", action="store_true",
                        help="CI: falha se futures_lab.paper nao for o broker")
    parser.add_argument("--price-tsv", help="painel TSV Date/Open/High/Low/Close")
    parser.add_argument("--signal-tsv",
                        help="painel TSV Date+F0,F3,Open,elegibilidade (posicao)")
    parser.add_argument("--expected-minutes", type=int, default=None,
                        help="aberturas esperadas/sessao (default 286: 09:15-14:00 incl.)")
    parser.add_argument("--expected-price-sha256", default=None)
    parser.add_argument("--expected-signal-sha256", default=None)
    parser.add_argument("--manifest-qf019", action="store_true",
                        help="exige os SHA256 auditados dos TSVs QF019")
    parser.add_argument("--signal-column", choices=("F0", "F3"), default="F3")
    parser.add_argument("--date-format", default="%m/%d/%Y %H:%M")
    parser.add_argument("--decimal", default=".")
    args = parser.parse_args()
    require = args.require_original_broker or \
        os.environ.get("QF_REQUIRE_ORIGINAL_BROKER") == "1"
    if args.self_test:
        self_test(require_original_broker=require)
    elif args.price_tsv and args.signal_tsv:
        config = replace(
            FrozenConfig(),
            expected_minutes_per_session=args.expected_minutes,
            signal_column=args.signal_column,
            expected_price_sha256=QF019_PRICE_SHA256 if args.manifest_qf019
            else args.expected_price_sha256,
            expected_signal_sha256=QF019_SIGNAL_SHA256 if args.manifest_qf019
            else args.expected_signal_sha256)
        report = run_tsv(Path(args.price_tsv).read_bytes(),
                         Path(args.signal_tsv).read_bytes(), config=config,
                         require_original_broker=require,
                         date_format=args.date_format, decimal=args.decimal)
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        parser.print_help()
