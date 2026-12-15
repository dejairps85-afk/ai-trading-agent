#!/usr/bin/env python3
"""Ligacao explicita coletor MT5 (somente leitura) -> ShadowPipeline QF008.

Chat 7735864327: entregar a ligacao entre o coletor MT5 e o
ShadowPipeline, identificar entradas reais validas/ausentes, registrar
heartbeat e abstencoes por estagio, comparar agressor e relogio com o
Profit na mesma janela, sem fabricar insumos. Galego executa em Azure
somente leitura e publica comando, SHA, contadores reais por ativo e o
motivo exato de nao inferir.

O que esta ligacao FAZ:
  1. Confirma conta estritamente DEMO (fail-closed: sem confirmacao,
     nao coleta). Registra terminal_info/account_info sem credenciais.
  2. Coleta ticks brutos copy_ticks_range(COPY_TICKS_ALL) do par
     mini/cheio na janela declarada pelo operador, SEM aplicar
     deslocamento de relogio: a base do relogio da consulta e declarada
     (--query-clock-basis) e registrada, nunca corrigida em silencio.
  3. Valida linha a linha (qf_mt5_readonly_adapter.parse_tick):
     linhas invalidas sao contadas por motivo, nunca descartadas em
     silencio; lote com linha invalida bloqueia a inferencia.
  4. Inventaria entradas validas x ausentes/nao validadas por ativo.
  5. Compara agressor/relogio com referencia Profit da MESMA janela
     quando fornecida (agregados); compatibilidade de agregados NAO
     valida semantica de agressor negocio a negocio.
  6. So constroi bins/candidatos/features QF008 (base/history
     originais) se houver evidencia externa pinada de agressor,
     relogio e completude com REFERENCIA VERIFICAVEL vinculada aos
     hashes/contadores do lote capturado (Chat 7736027996). Declaracao
     com sha256 solto nao basta. Sem isso, registra abstencao de
     janela no ShadowPipeline com o motivo exato e os estagios
     features/inferencia/decisao/risco/execucao ficam
     'nao_executada' (distinto de contagem zero de oportunidade).
  7. Sem modelo pinado / sem corte aprovado: mesmo com features, o
     ShadowPipeline abstem (modelo_ausente_sem_pin /
     nenhum_corte_aprovado). Nenhuma superficie de ordem existe aqui.
  8. ContinuousShadowLink: loop prospectivo somente leitura com
     watermarks por simbolo, buffers limitados por retencao,
     deduplicacao de janelas sobrepostas (multiset no watermark),
     candidatos emitidos uma unica vez apos o fechamento da janela
     (bin k so apos watermark >= k+11s, tempo de decisao original),
     contadores/heartbeat e reconexao sem reprocessar candidatos.
     Tick tardio (< watermark) e contado e bloqueia o poll; nunca
     reescreve bin ja fechado em silencio.

Evidencia externa (--evidence-json) esperada, com pin externo
(--expected-evidence-sha256 = SHA-256 do JSON canonico da evidencia,
fornecido por quem auditou, nao recalculado como prova de autoridade).
Cada item carrega o conteudo da referencia auditada; o sha256 do item
e o SHA-256 canonico desse conteudo e o conteudo vincula o lote:
  {"aggressor": {"source":..., "reference":...,
                 "sha256": canonical_sha256(reference_content),
                 "symbols":[mini,full],
                 "window_from_msc":..., "window_to_msc":...,
                 "reference_content": {
                   "kind":"aggressor", "verdict":"validated",
                   "symbols":[mini,full],
                   "window_from_msc":..., "window_to_msc":...,
                   "batch":{SYM:{"events_sha256_valid_rows":<hex64>,
                     "valid_rows":int,"trades":int,
                     "buy_volume_real":num,"sell_volume_real":num,
                     "unknown_volume_real":num,
                     "first_time_msc":int,"last_time_msc":int}},
                   "reconciliation":{"method":...,
                     "per_symbol":{SYM:{"compared_trades":int,
                       "mismatches":0,
                       "compared_buy_volume":num,
                       "compared_sell_volume":num}}}}},
   "clock": {..., "timestamp_basis":
             "epoch_ms_utc" | "server_label_ms_as_sao_paulo_wall",
             "reference_content": {..., "timestamp_basis":...,
               "reconciliation":{"method":...,"per_symbol":
                 {SYM:{"compared_events":int,"mismatches":0,
                       "max_abs_delta_ms":num,"tolerance_ms":num}}}}},
   "completeness": {..., "reference_content": {...,
               "reconciliation":{"method":...,"per_symbol":
                 {SYM:{"expected_events":int,"missing_events":0,
                       "extra_events":0,
                       "coverage_complete":true}}}}}}
make_bound_evidence() monta esse formato a partir dos contadores do
lote e das reconciliacoes do auditor; montar nao valida semantica --
validate_evidence() confere pin, hash do conteudo, vinculo ao lote
capturado e consistencia da reconciliacao antes de liberar features.
Referencia Profit (--profit-reference-json), mesma janela:
  {"source":..., "sha256":<hex64>,
   "window":{"from_msc":..., "to_msc":..., "basis":...},
   "symbols":{SYM:{"trades":int,"buy_volume":num,"sell_volume":num,
                   "unknown_volume":num,"first_msc":int,"last_msc":int}}}
"""
import argparse
import hashlib
import json
import math
import re
import sys
import time
from collections import Counter, defaultdict
from dataclasses import replace as _dc_replace
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from profit_rf_confidence import base, examples as original_examples, history
from profit_rf_pilot import END, START, scan as original_scan
from qf008_reproduction_entrypoint import ShadowPipeline
from qf008_reproduction_prep import ARM_FEATURES, load_classifier_manifest
from qf_mt5_readonly_adapter import (
    FLAG_BUY, FLAG_SELL, collect_book_snapshots, events_sha256,
    integrity_gate, integrity_report, parse_tick,
)

LINK_VERSION = "qf-mt5-shadow-link-v2"
_PAIR_PREFIX = {"WDO": ("WDO", "DOL"), "WIN": ("WIN", "IND")}
_SYMBOL_RE = re.compile(r"^(WIN|WDO|IND|DOL)([A-Z]\d{2})$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_TIMESTAMP_BASES = ("epoch_ms_utc", "server_label_ms_as_sao_paulo_wall")


def _scalar(v):
    return v.item() if hasattr(v, "item") else v


def _attr(obj, name):
    if obj is None:
        return None
    if isinstance(obj, dict):
        return _scalar(obj.get(name))
    return _scalar(getattr(obj, name, None))


def canonical_sha256(payload):
    blob = json.dumps(payload, sort_keys=True,
                      separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()


def validate_pair(mini, full):
    """Par mini/cheio mesmo ativo e vencimento; retorna asset."""
    m, f = _SYMBOL_RE.fullmatch(mini or ""), _SYMBOL_RE.fullmatch(full or "")
    if not m or not f:
        raise ValueError("simbolo_invalido")
    for asset, (mini_prefix, full_prefix) in _PAIR_PREFIX.items():
        if m.group(1) == mini_prefix and f.group(1) == full_prefix:
            if m.group(2) != f.group(2):
                raise ValueError("vencimento_mini_cheio_divergente")
            return asset
    raise ValueError("par_mini_cheio_incompativel")


def confirm_demo(mt5):
    """Fail-closed: so coleta com conta DEMO confirmada pelo terminal."""
    account = mt5.account_info() if hasattr(mt5, "account_info") else None
    terminal = mt5.terminal_info() if hasattr(mt5, "terminal_info") else None
    demo_mode = getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", 0)
    trade_mode = _attr(account, "trade_mode")
    server = _attr(account, "server")
    confirmed = (trade_mode == demo_mode and isinstance(server, str)
                 and "DEMO" in server.upper())
    return {
        "demo_confirmed": bool(confirmed),
        "account_trade_mode": trade_mode,
        "account_server": server,
        "account_trade_allowed": _attr(account, "trade_allowed"),
        "account_trade_expert": _attr(account, "trade_expert"),
        "terminal_trade_allowed": _attr(terminal, "trade_allowed"),
        "terminal_tradeapi_disabled": _attr(terminal, "tradeapi_disabled"),
        "credentials_recorded": False,
    }


def parse_batch_diagnostic(raw, *, symbol):
    """Valida linha a linha; invalida conta e bloqueia, nao some."""
    names = getattr(getattr(raw, "dtype", None), "names", None)
    rows = list(raw) if raw is not None else []
    ticks, invalid = [], {}
    for i, row in enumerate(rows):
        try:
            ticks.append(parse_tick(row, symbol=symbol, seq=i))
        except ValueError as exc:
            reason = str(exc)
            invalid[reason] = invalid.get(reason, 0) + 1
    times = [t.time_msc for t in ticks]
    reordering = any(b < a for a, b in zip(times, times[1:]))
    return {"raw_rows": len(rows), "ticks": tuple(ticks),
            "invalid_rows": sum(invalid.values()),
            "invalid_by_reason": invalid, "reordering": reordering,
            "structured_fields": list(names) if names else None}


def symbol_counters(symbol, batch, book):
    ticks = batch["ticks"]
    trades = [t for t in ticks if t.is_trade]
    sided = [t for t in trades if t.aggressor]
    unknown = [t for t in trades if not t.aggressor]
    counters = {
        "symbol": symbol,
        "raw_rows": batch["raw_rows"],
        "valid_rows": len(ticks),
        "invalid_rows": batch["invalid_rows"],
        "invalid_by_reason": batch["invalid_by_reason"],
        "reordering": batch["reordering"],
        "trades": len(trades),
        "quotes_only": sum(1 for t in ticks
                           if t.is_quote and not t.is_trade),
        "trades_sided": len(sided),
        "trades_unknown_side": len(unknown),
        "aggressor_conflicts": sum(
            1 for t in trades
            if (t.flags & FLAG_BUY) and (t.flags & FLAG_SELL)),
        "buy_volume_real": sum(t.volume_real for t in sided
                               if t.aggressor == "BUY"),
        "sell_volume_real": sum(t.volume_real for t in sided
                                if t.aggressor == "SELL"),
        "unknown_volume_real": sum(t.volume_real for t in unknown),
        "trade_volume_real": sum(t.volume_real for t in trades),
        "aggressor_coverage_indication": (
            len(sided) / len(trades)) if trades else None,
        "first_time_msc": ticks[0].time_msc if ticks else None,
        "last_time_msc": ticks[-1].time_msc if ticks else None,
        "equal_timestamps": sum(
            1 for a, b in zip(ticks, ticks[1:])
            if a.time_msc == b.time_msc),
        "events_sha256_valid_rows": events_sha256(ticks) if ticks else None,
        "book": book,
    }
    if ticks and not batch["invalid_rows"] and not batch["reordering"]:
        report = integrity_report(ticks)
        counters["integrity"] = report
        counters["integrity_gate"] = integrity_gate(report)
    else:
        counters["integrity"] = None
        counters["integrity_gate"] = {
            "verdict": "BLOCK",
            "reasons": ("lote_invalido_ou_vazio",)}
    return counters


def input_inventory(asset, counters_by_symbol, *, profit_compared,
                    evidence_status, model_present):
    """Entradas validas x ausentes/nao validadas; nada imputado."""
    any_ticks = any(c["valid_rows"] for c in counters_by_symbol.values())
    any_book = any((c["book"] or {}).get("snapshots")
                   for c in counters_by_symbol.values())
    valid = []
    if any_ticks:
        valid += ["simbolos_mini_cheio_mesmo_vencimento",
                  "campos_tick_time_time_msc_bid_ask_last_volume_"
                  "volume_real_flags",
                  "indicacao_flags_buy_sell_do_provedor",
                  "relogio_de_chegada_monotonico_e_utc_da_vm"]
    if any_book:
        valid.append("snapshots_book_por_preco_mbp")
    missing = [
        "agressor_validado_contra_profit_negocio_a_negocio",
        "relogio_timestamp_reconciliado_contra_profit",
        "completude_cobertura_da_janela_com_evidencia_independente",
        "bins_10s_cheio_mini_sincronizados_validados",
        "candidato_e_features_qf008_validados",
        "corte_aprovado",
        "gestao_de_risco_aprovada",
    ]
    if not model_present:
        missing.append(f"modelo_{asset.lower()}_pinado")
    if not profit_compared:
        missing.append("comparacao_profit_mesma_janela")
    not_required = ["book_mbo_ofi_eventos_por_ordem"
                    " (nao exigido pelo tape QF008; exigido pelo "
                    "forest WIN, trilha separada)"]
    for kind in ("aggressor", "clock", "completeness"):
        if evidence_status.get(kind) == "valida_vinculada_e_pinada":
            missing = [m for m in missing if not m.startswith(
                {"aggressor": "agressor_validado",
                 "clock": "relogio_timestamp",
                 "completeness": "completude_cobertura"}[kind])]
            valid.append(f"evidencia_externa_{kind}_vinculada_e_pinada")
    return {"valid_inputs": valid, "missing_or_unvalidated_inputs": missing,
            "not_required_for_qf008_tape": not_required,
            "evidence_status": evidence_status}


def compare_profit(counters_by_symbol, reference, *,
                   volume_tolerance=1e-9, time_tolerance_ms=0):
    """Compara agregados MT5 x Profit mesma janela; nao valida agressor."""
    if reference is None:
        return {"status": "nao_executada",
                "reason": "comparacao_profit_ausente"}
    if not isinstance(reference, dict) \
            or not _HEX64.fullmatch(str(reference.get("sha256", ""))) \
            or not isinstance(reference.get("symbols"), dict):
        return {"status": "referencia_invalida",
                "reason": "referencia_profit_sem_sha256_ou_simbolos"}
    per_symbol, divergences = {}, []
    for symbol, counters in counters_by_symbol.items():
        ref = reference["symbols"].get(symbol)
        if not isinstance(ref, dict):
            per_symbol[symbol] = {"status": "simbolo_ausente_na_referencia"}
            divergences.append(f"{symbol}:ausente_na_referencia")
            continue
        diffs = {}
        pairs = (("trades", counters["trades"], ref.get("trades")),
                 ("buy_volume", counters["buy_volume_real"],
                  ref.get("buy_volume")),
                 ("sell_volume", counters["sell_volume_real"],
                  ref.get("sell_volume")),
                 ("unknown_volume", counters["unknown_volume_real"],
                  ref.get("unknown_volume")),
                 ("first_msc", counters["first_time_msc"],
                  ref.get("first_msc")),
                 ("last_msc", counters["last_time_msc"],
                  ref.get("last_msc")))
        for name, mt5_value, profit_value in pairs:
            if profit_value is None or mt5_value is None:
                diffs[name] = {"mt5": mt5_value, "profit": profit_value,
                               "diff": None}
                divergences.append(f"{symbol}:{name}_ausente")
                continue
            diff = mt5_value - profit_value
            tol = time_tolerance_ms if name.endswith("_msc") \
                else volume_tolerance
            diffs[name] = {"mt5": mt5_value, "profit": profit_value,
                           "diff": diff}
            if abs(diff) > tol:
                divergences.append(f"{symbol}:{name}_divergente")
        per_symbol[symbol] = {"diffs": diffs}
    return {
        "status": "divergente" if divergences
                  else "compativel_nos_agregados",
        "source": reference.get("source"),
        "reference_sha256": reference["sha256"],
        "window": reference.get("window"),
        "per_symbol": per_symbol, "divergences": divergences,
        "aggressor_semantics_validated": False,
        "note": "agregados compativeis nao provam agressor/relogio "
                "negocio a negocio; evidencia externa pinada exigida",
    }


_EVIDENCE_KINDS = ("aggressor", "clock", "completeness")
_BATCH_FIELDS = ("events_sha256_valid_rows", "valid_rows", "trades",
                 "buy_volume_real", "sell_volume_real",
                 "unknown_volume_real", "first_time_msc", "last_time_msc")


def _is_int(v):
    return type(v) is int


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) \
        and math.isfinite(v)


def batch_binding(counters_by_symbol):
    """Vinculo do lote capturado: hash dos eventos + contadores."""
    return {symbol: {field: counters.get(field) for field in _BATCH_FIELDS}
            for symbol, counters in counters_by_symbol.items()}


def make_bound_evidence(counters_by_symbol, *, mini, full, from_msc, to_msc,
                        source, reference, reconciliations,
                        timestamp_basis):
    """Monta evidencia com referencia verificavel vinculada ao lote.

    reconciliations: dict kind -> dict do auditor (method/per_symbol).
    Montar nao valida semantica: quem audita fornece a reconciliacao
    negocio a negocio; validate_evidence confere consistencia/vinculo.
    O pin externo (canonical_sha256 do retorno) deve ser fornecido por
    quem auditou, fora deste objeto.
    """
    batch = batch_binding(counters_by_symbol)
    evidence = {}
    for kind in _EVIDENCE_KINDS:
        content = {
            "kind": kind, "verdict": "validated",
            "symbols": [mini, full],
            "window_from_msc": from_msc, "window_to_msc": to_msc,
            "batch": batch,
            "reconciliation": reconciliations[kind],
        }
        if kind == "clock":
            content["timestamp_basis"] = timestamp_basis
        item = {
            "source": source, "reference": f"{reference}:{kind}",
            "sha256": canonical_sha256(content),
            "symbols": [mini, full],
            "window_from_msc": from_msc, "window_to_msc": to_msc,
            "reference_content": content,
        }
        if kind == "clock":
            item["timestamp_basis"] = timestamp_basis
        evidence[kind] = item
    return evidence


def _reconciliation_ok(kind, reconciliation, counters_by_symbol, mini, full):
    if not isinstance(reconciliation, dict) \
            or not isinstance(reconciliation.get("method"), str) \
            or not reconciliation["method"] \
            or not isinstance(reconciliation.get("per_symbol"), dict):
        return False
    for symbol in (mini, full):
        rec = reconciliation["per_symbol"].get(symbol)
        counters = counters_by_symbol.get(symbol) or {}
        if not isinstance(rec, dict):
            return False
        if kind == "aggressor":
            if not (_is_int(rec.get("compared_trades"))
                    and rec["compared_trades"] == counters.get("trades")
                    and rec.get("mismatches") == 0
                    and _is_num(rec.get("compared_buy_volume"))
                    and abs(rec["compared_buy_volume"]
                            - counters.get("buy_volume_real", -1)) <= 1e-9
                    and _is_num(rec.get("compared_sell_volume"))
                    and abs(rec["compared_sell_volume"]
                            - counters.get("sell_volume_real", -1)) <= 1e-9):
                return False
        elif kind == "clock":
            if not (_is_int(rec.get("compared_events"))
                    and rec["compared_events"] == counters.get("valid_rows")
                    and rec.get("mismatches") == 0
                    and _is_num(rec.get("max_abs_delta_ms"))
                    and _is_num(rec.get("tolerance_ms"))
                    and 0 <= rec["max_abs_delta_ms"] <= rec["tolerance_ms"]):
                return False
        else:  # completeness
            if not (_is_int(rec.get("expected_events"))
                    and rec["expected_events"] == counters.get("valid_rows")
                    and rec.get("missing_events") == 0
                    and rec.get("extra_events") == 0
                    and rec.get("coverage_complete") is True):
                return False
    return True


def _evidence_item_reason(kind, item, *, mini, full, from_msc, to_msc,
                          counters_by_symbol):
    """None se valido; senao motivo exato da rejeicao (fail-closed)."""
    if not isinstance(item, dict) \
            or not isinstance(item.get("source"), str) or not item["source"] \
            or not isinstance(item.get("reference"), str) \
            or not item["reference"] \
            or not _HEX64.fullmatch(str(item.get("sha256", ""))) \
            or set(item.get("symbols") or ()) != {mini, full} \
            or not _is_int(item.get("window_from_msc")) \
            or not _is_int(item.get("window_to_msc")) \
            or item["window_from_msc"] > from_msc \
            or item["window_to_msc"] < to_msc:
        return "metadados_ou_janela_invalidos"
    content = item.get("reference_content")
    if not isinstance(content, dict):
        return "referencia_sem_conteudo_verificavel"
    if canonical_sha256(content) != item["sha256"]:
        return "hash_referencia_divergente_do_conteudo"
    if content.get("kind") != kind or content.get("verdict") != "validated" \
            or set(content.get("symbols") or ()) != {mini, full} \
            or not _is_int(content.get("window_from_msc")) \
            or not _is_int(content.get("window_to_msc")) \
            or content["window_from_msc"] > from_msc \
            or content["window_to_msc"] < to_msc:
        return "conteudo_referencia_nao_vinculado_par_janela"
    if not counters_by_symbol:
        return "lote_capturado_ausente_para_vinculo"
    # Vinculo aos eventos capturados: hash e contadores exatos do lote.
    if content.get("batch") != batch_binding(counters_by_symbol):
        return "vinculo_hashes_lote_divergente"
    if kind == "clock":
        basis = item.get("timestamp_basis")
        if basis not in _TIMESTAMP_BASES \
                or content.get("timestamp_basis") != basis:
            return "base_timestamp_invalida_ou_divergente"
    if not _reconciliation_ok(kind, content.get("reconciliation"),
                              counters_by_symbol, mini, full):
        return "reconciliacao_inconsistente_com_lote"
    return None


def validate_evidence(evidence, expected_sha256, *, mini, full,
                      from_msc, to_msc, counters_by_symbol=None):
    """Evidencia com referencia verificavel vinculada ao lote capturado.

    Retorna (status, timestamp_basis, detalhes_por_kind). So libera
    features quem passar pin externo + hash do conteudo da referencia
    + vinculo exato aos hashes/contadores do lote + reconciliacao
    consistente. Declaracao solta com sha256 qualquer e rejeitada.
    """
    status = {k: "ausente" for k in _EVIDENCE_KINDS}
    details = {k: "evidencia_ausente" for k in _EVIDENCE_KINDS}
    if evidence is None:
        return status, None, details
    if not expected_sha256:
        return ({k: "sem_pin_externo" for k in status}, None,
                {k: "pin_externo_ausente" for k in status})
    if canonical_sha256(evidence) != expected_sha256:
        return ({k: "pin_externo_divergente" for k in status}, None,
                {k: "pin_externo_divergente" for k in status})
    basis = None
    for kind in status:
        item = evidence.get(kind) if isinstance(evidence, dict) else None
        reason = _evidence_item_reason(
            kind, item, mini=mini, full=full, from_msc=from_msc,
            to_msc=to_msc, counters_by_symbol=counters_by_symbol)
        details[kind] = reason or "referencia_verificavel_vinculada_ao_lote"
        status[kind] = "valida_vinculada_e_pinada" if reason is None \
            else "invalida_ou_nao_vinculada"
        if kind == "clock" and reason is None:
            basis = item.get("timestamp_basis")
    return status, basis, details


def _session_second(time_msc, basis, session_date):
    """Segundo do dia America/Sao_Paulo conforme base VALIDADA."""
    if basis == "epoch_ms_utc":
        dt = datetime.fromtimestamp(time_msc / 1000,
                                    tz=timezone.utc).astimezone(
                                        ZoneInfo("America/Sao_Paulo"))
    elif basis == "server_label_ms_as_sao_paulo_wall":
        dt = datetime.fromtimestamp(time_msc / 1000, tz=timezone.utc)
        dt = dt.replace(tzinfo=None)
    else:
        raise ValueError("base_timestamp_nao_validada")
    if dt.date().isoformat() != session_date:
        return None
    return dt.hour * 3600 + dt.minute * 60 + dt.second


def build_bins(ticks, *, basis, session_date, lot):
    """Bins 10s Buyer/Seller como scan() original; desconhecido marca bin.

    Retorna (bins, unknown_bins, diag). Volume nao inteiro positivo em
    negocio bloqueia o bin (contratos sao inteiros no tape original).
    """
    bins, unknown, diag = {}, set(), {"outside_session": 0,
                                      "quotes_ignored": 0,
                                      "non_integer_volume": 0}
    for tick in ticks:
        if not tick.is_trade:
            diag["quotes_ignored"] += 1
            continue
        second = _session_second(tick.time_msc, basis, session_date)
        if second is None or not START <= second < END:
            diag["outside_session"] += 1
            continue
        k = second - second % 10
        qty = tick.volume_real
        if qty <= 0 or qty != int(qty):
            diag["non_integer_volume"] += 1
            unknown.add(k)
            continue
        if tick.aggressor is None:
            unknown.add(k)
            continue
        cell = bins.setdefault(k, [0, 0, 0, 0])
        j = 0 if tick.aggressor == "BUY" else 1
        cell[j] += int(qty)
        if qty >= lot:
            cell[j + 2] += int(qty)
    return bins, unknown, diag


def candidate_features(mini_bins, full_bins, *, arm):
    """Candidatos imbalance mini >=20% e features base/history originais.

    Sem label/futuro: decisao em k+11 usa so bin k e historico <=k.
    """
    out = []
    for k, a in sorted(mini_bins.items()):
        d, v = a[0] - a[1], a[0] + a[1]
        if v <= 0 or abs(d) * 5 < v or k + 21 >= END:
            continue
        side = 1 if d > 0 else -1
        x = base(a, side) + [side]
        vectors = {"mini_original": x}
        if arm in ("paired_original", "paired_extended"):
            b = full_bins.get(k)
            if b is None:
                out.append({"bin_second": k, "side": side,
                            "features": None,
                            "reason": "bin_cheio_ausente_no_candidato"})
                continue
            vectors["paired_original"] = x + base(b, side)
        if arm in ("mini_extended", "paired_extended"):
            z = x + history(mini_bins, k, side)
            vectors["mini_extended"] = z
            if arm == "paired_extended":
                vectors["paired_extended"] = \
                    z + base(full_bins[k], side) + history(full_bins, k, side)
        names = ARM_FEATURES[arm]
        out.append({"bin_second": k, "side": side,
                    "features": dict(zip(names, vectors[arm])),
                    "reason": None})
    return out


def original_vector_equivalence(*, mini_entry, full_entry, day,
                                mini_symbol, full_symbol, tick,
                                mini_ticks, full_ticks, basis,
                                session_date, tolerance=1e-12):
    """Equivalencia MT5 x scan()/examples() originais, sem fit.

    mini_entry/full_entry: entradas do manifesto Profit ({path, sha256,
    rows}) lidas pelo scan() original (hash conferido por ele).
    Compara bins 10s e os vetores dos 4 bracos nos candidatos utilizaveis
    do examples() original, incluindo aquecimento 30s (history com
    mascaras k/k-10/k-20), limites START/END e corte de decisao
    k+21 < END. Divergencia de cobertura (candidato MT5 sem endpoint
    de preco p/ label, etc.) e reportada, nao escondida.
    """
    tick = tick if isinstance(tick, Decimal) else Decimal(str(tick))
    full_bins_o, _, _ = original_scan(full_entry, day, full_symbol, tick, 100)
    mini_bins_o, prices_o, _ = original_scan(mini_entry, day, mini_symbol,
                                             tick, 250)
    rows, coverage = original_examples(full_bins_o, mini_bins_o, prices_o)
    mini_bins, mini_unknown, mini_diag = build_bins(
        mini_ticks, basis=basis, session_date=session_date, lot=250)
    full_bins, full_unknown, full_diag = build_bins(
        full_ticks, basis=basis, session_date=session_date, lot=100)
    diffs = []
    if dict(mini_bins_o) != mini_bins:
        diffs.append("bins_mini_divergentes")
    if dict(full_bins_o) != full_bins:
        diffs.append("bins_cheio_divergentes")
    # Bins utilizaveis na ordem do examples() original (criterios dele).
    usable_ks = []
    for k, a in sorted(mini_bins_o.items()):
        d, v = a[0] - a[1], a[0] + a[1]
        if abs(d) * 5 < v or k + 21 >= END:
            continue
        if k not in full_bins_o or k + 11 not in prices_o \
                or k + 21 not in prices_o:
            continue
        usable_ks.append(k)
    if len(usable_ks) != len(rows):
        diffs.append("contagem_candidatos_utilizaveis_divergente")
    arms = ("mini_original", "paired_original", "mini_extended",
            "paired_extended")
    mt5_by_arm = {}
    for arm in arms:
        mt5_by_arm[arm] = {c["bin_second"]: c
                           for c in candidate_features(mini_bins, full_bins,
                                                       arm=arm)}
    vectors_compared = 0
    for row, k in zip(rows, usable_ks):
        for i, arm in enumerate(arms):
            cand = mt5_by_arm[arm].get(k)
            if cand is None or cand["features"] is None:
                diffs.append(f"{arm}:candidato_ausente_bin_{k}")
                continue
            vector = [cand["features"][name] for name in ARM_FEATURES[arm]]
            vectors_compared += 1
            if len(vector) != len(row[i]) or any(
                    abs(x - y) > tolerance for x, y in zip(vector, row[i])):
                diffs.append(f"{arm}:vetor_divergente_bin_{k}")
    return {
        "bins_equal": not any(d.startswith("bins_") for d in diffs),
        "vectors_equal": not diffs,
        "diffs": diffs,
        "usable_candidate_bins": usable_ks,
        "original_coverage": coverage,
        "mt5_candidate_bins_by_arm": {
            arm: sorted(mt5_by_arm[arm]) for arm in arms},
        "vectors_compared": vectors_compared,
        "mini_unknown_bins": sorted(mini_unknown),
        "full_unknown_bins": sorted(full_unknown),
        "mini_diag": mini_diag, "full_diag": full_diag,
        "warmup_history_bins": [START, START + 10, START + 20],
        "decision_cutoff": "k+21<END",
        "fit_executed": False,
    }


class ContinuousShadowLink:
    """Ligacao continua somente leitura: watermarks, buffers, reconexao.

    Sessao unica (session_date). Cada poll coleta janela sobreposta;
    ticks ja vistos sao descartados por watermark + multiset de chaves
    no timestamp do watermark (duplicata legitima identica no mesmo ms
    so entra pelo excedente). Buffer por simbolo limitado a
    retention_s atras do watermark. Candidato do bin k so e emitido
    uma vez, apos watermark de sessao >= k+11 (fechamento + decisao),
    e apenas com evidencia verificavel vinculada ao lote retido no
    buffer naquele poll; lote novo exige evidencia reemitida pelo
    auditor (update_evidence), senao abstem. Sem superficie de ordem.
    """

    def __init__(self, mt5, *, mini, full, session_date,
                 arm="paired_extended", model_manifest=None,
                 retention_s=300, evidence=None,
                 expected_evidence_sha256=None, profit_reference=None):
        self.asset = validate_pair(mini, full)
        if not _is_int(retention_s) or retention_s < 120:
            raise ValueError("retencao_minima_120s_historico_e_fechamento")
        self.mt5, self.mini, self.full = mt5, mini, full
        self.session_date, self.arm = session_date, arm
        self.retention_s = retention_s
        self.pipeline = ShadowPipeline(asset=self.asset, arm=arm,
                                       model_manifest=model_manifest,
                                       cut=None)
        self.model_manifest = model_manifest
        self.evidence = evidence
        self.expected_evidence_sha256 = expected_evidence_sha256
        self.profit_reference = profit_reference
        self.buffers = {mini: [], full: []}
        self.watermarks_msc = {mini: None, full: None}
        self._seen_at_watermark = {mini: Counter(), full: Counter()}
        self.processed_candidate_bins = set()
        self.polls = 0
        self.reconnects = 0
        self.duplicates_discarded = 0
        self.late_discarded = 0
        self.pruned_ticks = 0
        self.candidates_emitted = 0
        self._last_primary_blocker = None

    def update_evidence(self, evidence, expected_evidence_sha256,
                        profit_reference=None):
        """Auditor reemite evidencia vinculada ao lote retido atual."""
        self.evidence = evidence
        self.expected_evidence_sha256 = expected_evidence_sha256
        if profit_reference is not None:
            self.profit_reference = profit_reference

    @staticmethod
    def _tick_key(tick):
        return (tick.time_msc, tick.bid, tick.ask, tick.last, tick.volume,
                tick.volume_real, tick.flags)

    def _try_reconnect(self):
        initialize = getattr(self.mt5, "initialize", None)
        if initialize is None:
            return False
        self.reconnects += 1
        try:
            return bool(initialize())
        except Exception:
            return False

    def _ingest(self, symbol, ticks):
        # Dedupe por multiset de chaves ja retidas no buffer: tick de
        # janela sobreposta ja visto e duplicata (nao tardio); excedente
        # identico legitimo entra; tick novo atras do watermark e
        # tardio, contado e bloqueia o poll (nunca reescreve bin).
        accepted, duplicates, late = [], 0, 0
        buffer_keys = Counter(self._tick_key(t)
                              for t in self.buffers[symbol])
        batch_seen = Counter()
        for tick in ticks:
            key = self._tick_key(tick)
            batch_seen[key] += 1
            if batch_seen[key] <= buffer_keys[key]:
                duplicates += 1
                continue
            watermark = self.watermarks_msc[symbol]
            if watermark is not None and tick.time_msc < watermark:
                late += 1
                continue
            if watermark is None or tick.time_msc > watermark:
                self.watermarks_msc[symbol] = tick.time_msc
                self._seen_at_watermark[symbol] = Counter()
            self._seen_at_watermark[symbol][key] += 1
            # seq = posicao no lote retido: hash do lote continuo igual
            # ao hash de captura unica dos mesmos eventos ordenados.
            accepted.append(_dc_replace(
                tick, seq=len(self.buffers[symbol]) + len(accepted)))
        self.buffers[symbol].extend(accepted)
        watermark = self.watermarks_msc[symbol]
        if watermark is not None:
            cutoff = watermark - self.retention_s * 1000
            before = len(self.buffers[symbol])
            self.buffers[symbol] = [t for t in self.buffers[symbol]
                                    if t.time_msc >= cutoff]
            pruned = before - len(self.buffers[symbol])
            self.pruned_ticks += pruned
            if pruned:
                self.buffers[symbol] = [
                    _dc_replace(t, seq=i)
                    for i, t in enumerate(self.buffers[symbol])]
        self.duplicates_discarded += duplicates
        self.late_discarded += late
        return accepted, duplicates, late

    def _buffer_counters(self):
        counters = {}
        for symbol in (self.mini, self.full):
            ticks = tuple(self.buffers[symbol])
            batch = {"raw_rows": len(ticks), "ticks": ticks,
                     "invalid_rows": 0, "invalid_by_reason": {},
                     "reordering": False, "structured_fields": None}
            counters[symbol] = symbol_counters(
                symbol, batch,
                {"snapshots": 0, "levels": 0, "empty": 0, "error": None})
        return counters

    def poll(self, *, from_epoch, to_epoch, query_clock_basis):
        if not (_is_int(from_epoch) and _is_int(to_epoch)
                and 0 < from_epoch < to_epoch):
            raise ValueError("janela_consulta_invalida")
        if not query_clock_basis:
            raise ValueError("base_relogio_consulta_nao_declarada")
        self.polls += 1
        started = time.monotonic()
        demo = confirm_demo(self.mt5)
        self.pipeline.heartbeat("validacao")
        poll_diag = {}
        blockers = []
        if not demo["demo_confirmed"]:
            self._try_reconnect()
            blockers.append("conta_demo_nao_confirmada")
        else:
            flags_all = getattr(self.mt5, "COPY_TICKS_ALL", 0)
            for symbol in (self.mini, self.full):
                error = None
                try:
                    raw = self.mt5.copy_ticks_range(
                        symbol,
                        datetime.fromtimestamp(from_epoch, tz=timezone.utc),
                        datetime.fromtimestamp(to_epoch, tz=timezone.utc),
                        flags_all)
                except Exception as exc:
                    raw, error = None, str(exc)
                self.pipeline.heartbeat("coletor")
                if raw is None:
                    if error is None and hasattr(self.mt5, "last_error"):
                        error = str(self.mt5.last_error())
                    self._try_reconnect()
                    blockers.append(f"erro_coletor:{symbol}")
                    poll_diag[symbol] = {"collector_error": error,
                                         "accepted": 0, "duplicates": 0,
                                         "late": 0, "invalid_rows": 0}
                    continue
                batch = parse_batch_diagnostic(raw, symbol=symbol)
                self.pipeline.heartbeat("ingestao")
                accepted, duplicates, late = self._ingest(
                    symbol, batch["ticks"])
                poll_diag[symbol] = {
                    "collector_error": None, "raw_rows": batch["raw_rows"],
                    "accepted": len(accepted), "duplicates": duplicates,
                    "late": late, "invalid_rows": batch["invalid_rows"],
                    "invalid_by_reason": batch["invalid_by_reason"],
                    "reordering": batch["reordering"]}
                if batch["invalid_rows"]:
                    blockers.append(f"lote_invalido:{symbol}")
                if batch["reordering"]:
                    blockers.append(f"reordenacao:{symbol}")
                if late:
                    blockers.append(f"tick_tardio_descartado:{symbol}")
        counters = self._buffer_counters()
        for symbol in (self.mini, self.full):
            if not counters[symbol]["valid_rows"] \
                    and f"erro_coletor:{symbol}" not in blockers \
                    and "conta_demo_nao_confirmada" not in blockers:
                blockers.append(f"sem_eventos_validos:{symbol}")
        profit_comparison = compare_profit(counters, self.profit_reference)
        if self.profit_reference is not None:
            self.pipeline.heartbeat("comparacao_profit")
        if profit_comparison["status"] == "divergente":
            blockers.append("comparacao_profit_divergente")
        evidence_status, basis, evidence_details = validate_evidence(
            self.evidence, self.expected_evidence_sha256,
            mini=self.mini, full=self.full,
            from_msc=from_epoch * 1000, to_msc=to_epoch * 1000,
            counters_by_symbol=counters)
        if evidence_status["aggressor"] != "valida_vinculada_e_pinada":
            blockers.append("agressor_nao_validado_contra_profit")
        if evidence_status["clock"] != "valida_vinculada_e_pinada":
            blockers.append("relogio_nao_reconciliado_contra_profit")
        if evidence_status["completeness"] != "valida_vinculada_e_pinada":
            blockers.append("completude_sem_evidencia_independente")
        if self.model_manifest is None:
            blockers.append(f"modelo_{self.asset.lower()}_ausente_sem_pin")
        blockers += ["nenhum_corte_aprovado", "gestao_risco_nao_aprovada"]
        lote_blocked = any(b.startswith(
            ("conta_demo", "erro_coletor", "lote_invalido", "reordenacao",
             "tick_tardio", "sem_eventos_validos", "agressor_nao_validado",
             "relogio_nao_reconciliado", "completude_sem_evidencia",
             "comparacao_profit_divergente")) for b in blockers)
        emitted = []
        watermark_second = None
        if not lote_blocked and basis:
            seconds = [_session_second(self.watermarks_msc[s], basis,
                                       self.session_date)
                       for s in (self.mini, self.full)]
            if all(s is not None for s in seconds):
                watermark_second = min(seconds)
            mini_bins, mini_unknown, _ = build_bins(
                self.buffers[self.mini], basis=basis,
                session_date=self.session_date, lot=250)
            full_bins, full_unknown, _ = build_bins(
                self.buffers[self.full], basis=basis,
                session_date=self.session_date, lot=100)
            for cand in candidate_features(mini_bins, full_bins,
                                           arm=self.arm):
                k = cand["bin_second"]
                if k in self.processed_candidate_bins:
                    continue
                if watermark_second is None or k + 11 > watermark_second:
                    continue  # janela ainda aberta; nao reprocessar depois
                self.processed_candidate_bins.add(k)
                self.candidates_emitted += 1
                relevant = {k, k - 10, k - 20} \
                    if "extended" in self.arm else {k}
                if relevant & mini_unknown or (
                        "paired" in self.arm and relevant & full_unknown):
                    record = self.pipeline.record_abstention(
                        "lado_desconhecido_no_bin_ou_historico",
                        stage="features", side=cand["side"],
                        scope="candidate")
                elif cand["features"] is None:
                    record = self.pipeline.record_abstention(
                        cand["reason"], stage="features",
                        side=cand["side"], scope="candidate")
                else:
                    record = self.pipeline.process_candidate(
                        cand["features"], side=cand["side"])
                emitted.append({"bin_second": k, "side": cand["side"],
                                "record": record})
        primary = blockers[0] if blockers else None
        if lote_blocked and primary != self._last_primary_blocker:
            self.pipeline.record_abstention(primary, stage="validacao")
        self._last_primary_blocker = primary if lote_blocked else None
        return {
            "link_version": LINK_VERSION, "continuous": True,
            "poll": self.polls, "asset": self.asset, "arm": self.arm,
            "mini": self.mini, "full": self.full,
            "session_date": self.session_date,
            "query_window": {"from_epoch": from_epoch,
                             "to_epoch": to_epoch,
                             "clock_basis_declared": query_clock_basis,
                             "shift_applied": None},
            "demo": demo, "poll_diag": poll_diag,
            "watermarks_msc": dict(self.watermarks_msc),
            "watermark_session_second": watermark_second,
            "buffer_sizes": {s: len(self.buffers[s])
                             for s in (self.mini, self.full)},
            "retention_s": self.retention_s,
            "duplicates_discarded_total": self.duplicates_discarded,
            "late_discarded_total": self.late_discarded,
            "pruned_ticks_total": self.pruned_ticks,
            "reconnects_total": self.reconnects,
            "processed_candidate_bins": sorted(
                self.processed_candidate_bins),
            "counters_by_symbol": counters,
            "evidence_status": evidence_status,
            "evidence_details": evidence_details,
            "profit_comparison": profit_comparison,
            "blockers": blockers,
            "exact_reason_not_inferring": primary,
            "candidates_emitted_this_poll": emitted,
            "candidates_emitted_total": self.candidates_emitted,
            "shadow": self.pipeline.report(),
            "order_permission": False,
            "elapsed_monotonic_s": time.monotonic() - started,
        }


def run_link(mt5, *, mini, full, from_epoch, to_epoch, query_clock_basis,
             session_date, arm="paired_extended", profit_reference=None,
             evidence=None, expected_evidence_sha256=None,
             model_manifest=None, book_snapshots=0,
             volume_tolerance=1e-9, time_tolerance_ms=0):
    """Coleta somente leitura e alimenta o ShadowPipeline sem fabricar."""
    asset = validate_pair(mini, full)
    if not (isinstance(from_epoch, int) and isinstance(to_epoch, int)
            and 0 < from_epoch < to_epoch):
        raise ValueError("janela_consulta_invalida")
    if not query_clock_basis:
        raise ValueError("base_relogio_consulta_nao_declarada")
    pipeline = ShadowPipeline(asset=asset, arm=arm,
                              model_manifest=model_manifest, cut=None)
    started_monotonic = time.monotonic()
    demo = confirm_demo(mt5)
    pipeline.heartbeat("validacao")
    report = {
        "link_version": LINK_VERSION, "asset": asset, "arm": arm,
        "mini": mini, "full": full, "session_date": session_date,
        "query_window": {"from_epoch": from_epoch, "to_epoch": to_epoch,
                         "clock_basis_declared": query_clock_basis,
                         "shift_applied": None},
        "demo": demo, "order_permission": False,
        "started_wall_utc": datetime.now(timezone.utc).isoformat(),
    }
    if not demo["demo_confirmed"]:
        pipeline.record_abstention("conta_demo_nao_confirmada",
                                   stage="validacao")
        report.update({"status": "blocked",
                       "exact_reason_not_inferring":
                           "conta_demo_nao_confirmada",
                       "counters_by_symbol": {},
                       "inventory": input_inventory(
                           asset, {}, profit_compared=False,
                           evidence_status={}, model_present=False),
                       "profit_comparison": compare_profit({}, None),
                       "shadow": pipeline.report()})
        return report

    flags_all = getattr(mt5, "COPY_TICKS_ALL", 0)
    batches, counters_by_symbol = {}, {}
    for symbol in (mini, full):
        arrival_before = {"monotonic": time.monotonic(),
                          "wall_utc_epoch": time.time()}
        raw = mt5.copy_ticks_range(
            symbol,
            datetime.fromtimestamp(from_epoch, tz=timezone.utc),
            datetime.fromtimestamp(to_epoch, tz=timezone.utc),
            flags_all)
        arrival_after = {"monotonic": time.monotonic(),
                         "wall_utc_epoch": time.time()}
        pipeline.heartbeat("coletor")
        if raw is None:
            error = mt5.last_error() if hasattr(mt5, "last_error") else None
            batches[symbol] = {"raw_rows": 0, "ticks": (),
                               "invalid_rows": 0, "invalid_by_reason": {},
                               "reordering": False,
                               "structured_fields": None,
                               "collector_error": str(error)}
        else:
            batches[symbol] = parse_batch_diagnostic(raw, symbol=symbol)
            batches[symbol]["collector_error"] = None
        pipeline.heartbeat("ingestao")
        book = {"snapshots": 0, "levels": 0, "empty": 0, "error": None}
        if book_snapshots:
            try:
                snaps = collect_book_snapshots(
                    mt5, symbol, n_snapshots=book_snapshots)
                book = {"snapshots": len(snaps),
                        "levels": sum(len(s.levels) for s in snaps),
                        "empty": sum(1 for s in snaps if s.empty),
                        "error": None,
                        "kind": "mbp_snapshot_por_preco_nao_mbo"}
            except Exception as exc:  # book nao e insumo QF008; registrar
                book["error"] = str(exc)
        counters = symbol_counters(symbol, batches[symbol], book)
        counters["collector_error"] = batches[symbol]["collector_error"]
        counters["arrival"] = {"before": arrival_before,
                               "after": arrival_after}
        counters_by_symbol[symbol] = counters

    pipeline.heartbeat("validacao")
    profit_comparison = compare_profit(
        counters_by_symbol, profit_reference,
        volume_tolerance=volume_tolerance,
        time_tolerance_ms=time_tolerance_ms)
    if profit_reference is not None:
        pipeline.heartbeat("comparacao_profit")
    from_msc, to_msc = from_epoch * 1000, to_epoch * 1000
    evidence_status, basis, evidence_details = validate_evidence(
        evidence, expected_evidence_sha256, mini=mini, full=full,
        from_msc=from_msc, to_msc=to_msc,
        counters_by_symbol=counters_by_symbol)
    inventory = input_inventory(
        asset, counters_by_symbol,
        profit_compared=profit_reference is not None,
        evidence_status=evidence_status,
        model_present=model_manifest is not None)

    blockers = []
    for symbol in (mini, full):
        c = counters_by_symbol[symbol]
        if c["collector_error"] is not None:
            blockers.append(f"erro_coletor:{symbol}")
        if c["invalid_rows"]:
            blockers.append(f"lote_invalido:{symbol}")
        if c["reordering"]:
            blockers.append(f"reordenacao:{symbol}")
        if not c["valid_rows"]:
            blockers.append(f"sem_eventos_validos:{symbol}")
    if profit_comparison["status"] == "divergente":
        blockers.append("comparacao_profit_divergente")
    if evidence_status["aggressor"] != "valida_vinculada_e_pinada":
        blockers.append("agressor_nao_validado_contra_profit")
    if evidence_status["clock"] != "valida_vinculada_e_pinada":
        blockers.append("relogio_nao_reconciliado_contra_profit")
    if evidence_status["completeness"] != "valida_vinculada_e_pinada":
        blockers.append("completude_sem_evidencia_independente")
    if model_manifest is None:
        blockers.append(f"modelo_{asset.lower()}_ausente_sem_pin")
    blockers.append("nenhum_corte_aprovado")
    blockers.append("gestao_risco_nao_aprovada")

    candidates = []
    if not any(b.startswith(("erro_coletor", "lote_invalido",
                             "reordenacao", "sem_eventos_validos",
                             "agressor_nao_validado",
                             "relogio_nao_reconciliado",
                             "completude_sem_evidencia",
                             "comparacao_profit_divergente"))
               for b in blockers):
        # Insumos validados por evidencia pinada: bins/features reais.
        mini_bins, mini_unknown, mini_diag = build_bins(
            batches[mini]["ticks"], basis=basis,
            session_date=session_date, lot=250)
        full_bins, full_unknown, full_diag = build_bins(
            batches[full]["ticks"], basis=basis,
            session_date=session_date, lot=100)
        report["bins"] = {
            "mini_bins": len(mini_bins), "full_bins": len(full_bins),
            "mini_unknown_bins": sorted(mini_unknown),
            "full_unknown_bins": sorted(full_unknown),
            "mini_diag": mini_diag, "full_diag": full_diag}
        for cand in candidate_features(mini_bins, full_bins, arm=arm):
            k = cand["bin_second"]
            relevant = {k, k - 10, k - 20} if "extended" in arm else {k}
            if relevant & mini_unknown or (
                    "paired" in arm and relevant & full_unknown):
                record = pipeline.record_abstention(
                    "lado_desconhecido_no_bin_ou_historico",
                    stage="features", side=cand["side"], scope="candidate")
            elif cand["features"] is None:
                record = pipeline.record_abstention(
                    cand["reason"], stage="features",
                    side=cand["side"], scope="candidate")
            else:
                record = pipeline.process_candidate(
                    cand["features"], side=cand["side"])
            candidates.append({"bin_second": k, "side": cand["side"],
                               "record": record})
        if not candidates:
            pipeline.record_abstention(
                "sem_candidato_imbalance_mini_20pct", stage="features")
    else:
        primary = blockers[0]
        pipeline.record_abstention(primary, stage="validacao")

    report.update({
        "status": "shadow_executed_read_only",
        "counters_by_symbol": counters_by_symbol,
        "inventory": inventory,
        "evidence_status": evidence_status,
        "evidence_details": evidence_details,
        "profit_comparison": profit_comparison,
        "blockers": blockers,
        "exact_reason_not_inferring": blockers[0] if blockers else None,
        "candidates": candidates,
        "shadow": pipeline.report(),
        "elapsed_monotonic_s": time.monotonic() - started_monotonic,
    })
    return report


# ---------------------------------------------------------------- self-test
def _tick(epoch_s, *, last, volume_real, flags, bid=5640.0, ask=5640.5):
    return {"time": epoch_s, "bid": bid, "ask": ask, "last": last,
            "volume": int(volume_real), "time_msc": epoch_s * 1000,
            "flags": flags, "volume_real": float(volume_real)}


class _FakeMT5:
    """Fixture rotulada: nao e terminal, conta nem dado de mercado."""
    ACCOUNT_TRADE_MODE_DEMO = 0
    COPY_TICKS_ALL = 0

    def __init__(self, ticks_by_symbol, *, demo=True):
        self._ticks = ticks_by_symbol
        self._demo = demo
        self.calls = []

    def account_info(self):
        return {"trade_mode": 0 if self._demo else 2,
                "server": "ClearInvestimentos-DEMO" if self._demo
                          else "ClearInvestimentos-REAL",
                "trade_allowed": True, "trade_expert": True}

    def terminal_info(self):
        return {"trade_allowed": True, "tradeapi_disabled": False}

    def initialize(self):
        self.calls.append(("initialize", None))
        return True

    def copy_ticks_range(self, symbol, date_from, date_to, flags):
        self.calls.append(("copy_ticks_range", symbol))
        lo, hi = int(date_from.timestamp()), int(date_to.timestamp())
        return [t for t in self._ticks.get(symbol, ())
                if lo <= t["time"] <= hi]

    def last_error(self):
        return (0, "fixture")

    def market_book_add(self, symbol):
        return True

    def market_book_get(self, symbol):
        return [(2, 5640.0, 10), (1, 5640.5, 7)]

    def market_book_release(self, symbol):
        return True


def _fixture_window():
    # Rotulo de parede 2026-12-15 09:20:00 SP como epoch (fixture).
    start = int(datetime(2026, 12, 15, 9, 20,
                         tzinfo=timezone.utc).timestamp())
    return start, start + 60


def _fixture_ticks(start):
    from qf_mt5_readonly_adapter import FLAG_BID, FLAG_ASK, FLAG_LAST, \
        FLAG_VOLUME
    buy = FLAG_BID | FLAG_ASK | FLAG_LAST | FLAG_VOLUME | FLAG_BUY
    sell = FLAG_LAST | FLAG_VOLUME | FLAG_SELL
    mini = [
        _tick(start - 20, last=5640.0, volume_real=100, flags=buy),
        _tick(start - 19, last=5640.0, volume_real=100, flags=sell),
        _tick(start - 10, last=5640.0, volume_real=100, flags=buy),
        _tick(start - 9, last=5640.0, volume_real=100, flags=sell),
        _tick(start + 1, last=5640.5, volume_real=300, flags=buy),
        _tick(start + 2, last=5640.0, volume_real=100, flags=sell),
    ]
    full = [
        _tick(start - 20, last=5640.0, volume_real=50, flags=buy),
        _tick(start - 19, last=5640.0, volume_real=50, flags=sell),
        _tick(start - 10, last=5640.0, volume_real=50, flags=buy),
        _tick(start - 9, last=5640.0, volume_real=50, flags=sell),
        _tick(start + 1, last=5640.5, volume_real=200, flags=buy),
        _tick(start + 2, last=5640.0, volume_real=50, flags=sell),
    ]
    return {"WDOF27": mini, "DOLF27": full}


def self_test():
    n = 0

    def check(cond, label):
        nonlocal n
        assert cond, label
        n += 1

    start, end = _fixture_window()
    ticks = _fixture_ticks(start)
    kw = dict(mini="WDOF27", full="DOLF27", from_epoch=start - 30,
              to_epoch=end, query_clock_basis="fixture_rotulo_declarado",
              session_date="2026-12-15")

    # 1) Sem Profit/evidencia/modelo: coleta, inventaria, abstem exato.
    report = run_link(_FakeMT5(ticks), book_snapshots=1, **kw)
    check(report["demo"]["demo_confirmed"], "demo confirmada fixture")
    check(report["counters_by_symbol"]["WDOF27"]["trades"] == 6,
          "contadores mini")
    check(report["exact_reason_not_inferring"]
          == "agressor_nao_validado_contra_profit", "motivo exato")
    stages = report["shadow"]["stages"]
    check(stages["coletor"]["status"] == "executada"
          and stages["features"]["status"] == "nao_executada"
          and stages["inferencia"]["status"] == "nao_executada"
          and stages["execucao"]["status"] == "nao_executada",
          "heartbeat distingue nao executada")
    check(report["shadow"]["counters"]["inference_calls"] == 0
          and report["shadow"]["counters"]["order_send_attempts"] == 0,
          "sem inferencia/ordem")
    check("agressor_validado_contra_profit_negocio_a_negocio"
          in report["inventory"]["missing_or_unvalidated_inputs"],
          "inventario ausentes")

    # 2) Profit compativel nos agregados nao valida agressor.
    reference = {"source": "fixture-profit", "sha256": "a" * 64,
                 "window": {"from_msc": (start - 30) * 1000,
                            "to_msc": end * 1000, "basis": "fixture"},
                 "symbols": {
                     "WDOF27": {"trades": 6, "buy_volume": 500,
                                "sell_volume": 300, "unknown_volume": 0,
                                "first_msc": (start - 20) * 1000,
                                "last_msc": (start + 2) * 1000},
                     "DOLF27": {"trades": 6, "buy_volume": 300,
                                "sell_volume": 150, "unknown_volume": 0,
                                "first_msc": (start - 20) * 1000,
                                "last_msc": (start + 2) * 1000}}}
    report2 = run_link(_FakeMT5(ticks), profit_reference=reference, **kw)
    check(report2["profit_comparison"]["status"]
          == "compativel_nos_agregados", "profit agregados")
    check(report2["profit_comparison"]["aggressor_semantics_validated"]
          is False
          and report2["exact_reason_not_inferring"]
          == "agressor_nao_validado_contra_profit",
          "agregado nao valida agressor")

    # 3) Evidencia verificavel vinculada ao lote (fixture): features
    # reais do bin, abstem sem modelo. Declaracao solta nao basta.
    def bound_evidence(ticks_by_symbol, from_epoch, to_epoch):
        counters = {}
        for symbol, rows in ticks_by_symbol.items():
            batch = parse_batch_diagnostic(rows, symbol=symbol)
            counters[symbol] = symbol_counters(
                symbol, batch, {"snapshots": 0, "levels": 0,
                                "empty": 0, "error": None})
        reconciliations = {
            "aggressor": {"method": "fixture_negocio_a_negocio",
                          "per_symbol": {
                              s: {"compared_trades": c["trades"],
                                  "mismatches": 0,
                                  "compared_buy_volume":
                                      c["buy_volume_real"],
                                  "compared_sell_volume":
                                      c["sell_volume_real"]}
                              for s, c in counters.items()}},
            "clock": {"method": "fixture_relogio",
                      "per_symbol": {
                          s: {"compared_events": c["valid_rows"],
                              "mismatches": 0, "max_abs_delta_ms": 0,
                              "tolerance_ms": 0}
                          for s, c in counters.items()}},
            "completeness": {"method": "fixture_completude",
                             "per_symbol": {
                                 s: {"expected_events": c["valid_rows"],
                                     "missing_events": 0,
                                     "extra_events": 0,
                                     "coverage_complete": True}
                                 for s, c in counters.items()}},
        }
        return make_bound_evidence(
            counters, mini="WDOF27", full="DOLF27",
            from_msc=from_epoch * 1000, to_msc=to_epoch * 1000,
            source="fixture-auditoria", reference="fixture-referencia",
            reconciliations=reconciliations,
            timestamp_basis="server_label_ms_as_sao_paulo_wall")

    evidence = bound_evidence(ticks, start - 30, end)
    # Adversarial: declaracao antiga (sha solto, sem conteudo) rejeitada.
    loose = {kind: {"source": "fixture-auditoria",
                    "reference": f"fixture-{kind}", "sha256": "b" * 64,
                    "symbols": ["WDOF27", "DOLF27"],
                    "window_from_msc": (start - 30) * 1000,
                    "window_to_msc": end * 1000}
             for kind in ("aggressor", "clock", "completeness")}
    loose["clock"]["timestamp_basis"] = "server_label_ms_as_sao_paulo_wall"
    loose_report = run_link(
        _FakeMT5(ticks), evidence=loose,
        expected_evidence_sha256=canonical_sha256(loose), **kw)
    check(loose_report["exact_reason_not_inferring"]
          == "agressor_nao_validado_contra_profit"
          and loose_report["evidence_details"]["aggressor"]
          == "referencia_sem_conteudo_verificavel"
          and not loose_report["candidates"],
          "declaracao sem referencia verificavel rejeitada")
    # Adversarial: conteudo adulterado apos o hash / lote divergente.
    import copy as _copy
    tampered = _copy.deepcopy(evidence)
    tampered["aggressor"]["reference_content"]["batch"]["WDOF27"][
        "events_sha256_valid_rows"] = "c" * 64
    tampered_report = run_link(
        _FakeMT5(ticks), evidence=tampered,
        expected_evidence_sha256=canonical_sha256(tampered), **kw)
    check(tampered_report["evidence_details"]["aggressor"]
          == "hash_referencia_divergente_do_conteudo"
          and not tampered_report["candidates"],
          "conteudo adulterado rejeitado")
    other_batch = bound_evidence(
        {"WDOF27": ticks["WDOF27"][:-1], "DOLF27": ticks["DOLF27"]},
        start - 30, end)
    other_report = run_link(
        _FakeMT5(ticks), evidence=other_batch,
        expected_evidence_sha256=canonical_sha256(other_batch), **kw)
    check(other_report["evidence_details"]["aggressor"]
          == "vinculo_hashes_lote_divergente"
          and not other_report["candidates"],
          "evidencia de outro lote rejeitada")
    report3 = run_link(_FakeMT5(ticks), profit_reference=reference,
                       evidence=evidence,
                       expected_evidence_sha256=canonical_sha256(evidence),
                       **kw)
    check(len(report3["candidates"]) == 1
          and report3["candidates"][0]["record"]["reason"]
          == "modelo_ausente_sem_pin", "candidato abstem sem modelo")
    check(report3["shadow"]["stages"]["features"]["status"]
          == "executada"
          and report3["shadow"]["stages"]["inferencia"]["status"]
          == "nao_executada", "features sem inferencia")
    mini_bins = build_bins(
        parse_batch_diagnostic(ticks["WDOF27"], symbol="WDOF27")["ticks"],
        basis="server_label_ms_as_sao_paulo_wall",
        session_date="2026-12-15", lot=250)[0]
    full_bins = build_bins(
        parse_batch_diagnostic(ticks["DOLF27"], symbol="DOLF27")["ticks"],
        basis="server_label_ms_as_sao_paulo_wall",
        session_date="2026-12-15", lot=100)[0]
    cand = candidate_features(mini_bins, full_bins, arm="paired_extended")
    check(abs(cand[0]["features"]["mini_imbalance_aligned"] - 0.5) < 1e-12,
          "feature imbalance original")

    # 4) Linha invalida conta e bloqueia; nao some em silencio.
    bad = {"WDOF27": ticks["WDOF27"] + [
               _tick(start + 3, last=5640.0, volume_real=1,
                     flags=ticks["WDOF27"][0]["flags"],
                     bid=5650.0, ask=5640.0)],
           "DOLF27": ticks["DOLF27"]}
    report4 = run_link(_FakeMT5(bad), **kw)
    check(report4["counters_by_symbol"]["WDOF27"]["invalid_rows"] == 1
          and report4["exact_reason_not_inferring"]
          == "lote_invalido:WDOF27", "lote invalido bloqueia")

    # 5) Conta nao-demo: nao coleta.
    fake = _FakeMT5(ticks, demo=False)
    report5 = run_link(fake, **kw)
    check(report5["status"] == "blocked" and not fake.calls,
          "nao-demo nao coleta")

    # 6) Vazio: heartbeat coletor, abstencao sem eventos.
    report6 = run_link(_FakeMT5({}), **kw)
    check(report6["exact_reason_not_inferring"]
          == "sem_eventos_validos:WDOF27"
          and report6["shadow"]["stages"]["coletor"]["status"]
          == "executada", "vazio registrado")

    # 7) Equivalencia vetores MT5 x scan()/examples() originais
    # (CSV Profit sintetico rotulado, sem fit): aquecimento 30s,
    # limites START/END e corte de decisao k+21<END.
    import csv as _csv
    import hashlib as _hashlib
    import tempfile
    from qf_mt5_readonly_adapter import FLAG_LAST as _FL, \
        FLAG_VOLUME as _FV
    buy_f = _FL | _FV | FLAG_BUY
    sell_f = _FL | _FV | FLAG_SELL
    day_start = int(datetime(2026, 12, 15, tzinfo=timezone.utc).timestamp())

    def trades_spec(mini_qty):
        # (segundo_sessao, lado, qtd) mini; cheio usa metade (min 10).
        spec = [(START - 10, "BUY", 1000), (START + 1, "BUY", 300),
                (START + 2, "SELL", 100), (START + 11, "BUY", 10),
                (START + 21, "SELL", 10), (START + 31, "SELL", 300),
                (START + 32, "BUY", 100), (START + 41, "BUY", 10),
                (START + 51, "BUY", 10), (END - 29, "BUY", 300),
                (END - 28, "SELL", 100), (END - 19, "BUY", 10),
                (END - 9, "BUY", 10), (END + 1, "BUY", 1000)]
        return [(sec, side, qty if mini_qty else max(10, qty // 2))
                for sec, side, qty in spec]

    def write_profit_csv(path, symbol, spec):
        rows = []
        for sec, side, qty in spec:
            clock = f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"
            rows.append([symbol, "12/15/2026", clock, "fixture-broker",
                         "5640.0", str(qty), "fixture",
                         "Buyer" if side == "BUY" else "Seller"])
        rows.sort(key=lambda r: r[2], reverse=True)  # scan: decrescente
        with open(path, "w", encoding="cp1252", newline="") as fh:
            _csv.writer(fh, delimiter=";").writerows(rows)
        digest = _hashlib.sha256(Path(path).read_bytes()).hexdigest()
        return {"path": str(path), "sha256": digest, "rows": len(rows)}

    def mt5_ticks(spec):
        return parse_batch_diagnostic(
            [_tick(day_start + sec, last=5640.0, volume_real=qty,
                   flags=buy_f if side == "BUY" else sell_f)
             for sec, side, qty in spec],
            symbol="WDOF27")["ticks"]

    with tempfile.TemporaryDirectory() as tmp:
        mini_entry = write_profit_csv(f"{tmp}/mini.csv", "WDOF27",
                                      trades_spec(True))
        full_entry = write_profit_csv(f"{tmp}/full.csv", "DOLF27",
                                      trades_spec(False))
        equiv = original_vector_equivalence(
            mini_entry=mini_entry, full_entry=full_entry,
            day="2026-12-15", mini_symbol="WDOF27",
            full_symbol="DOLF27", tick="0.5",
            mini_ticks=mt5_ticks(trades_spec(True)),
            full_ticks=parse_batch_diagnostic(
                [_tick(day_start + sec, last=5640.0, volume_real=qty,
                       flags=buy_f if side == "BUY" else sell_f)
                 for sec, side, qty in trades_spec(False)],
                symbol="DOLF27")["ticks"],
            basis="server_label_ms_as_sao_paulo_wall",
            session_date="2026-12-15")
    check(equiv["bins_equal"] and equiv["vectors_equal"]
          and equiv["vectors_compared"] >= 12
          and equiv["fit_executed"] is False,
          "equivalencia vetores scan/examples originais")
    check(START in equiv["usable_candidate_bins"]
          and END - 30 in equiv["usable_candidate_bins"]
          and END - 20 not in equiv["usable_candidate_bins"],
          "aquecimento/limites/corte decisao equivalencia")

    # 8) Ligacao continua: watermark, dedupe sobreposicao, candidato
    # uma unica vez apos fechamento, buffer limitado, reconexao.
    closing = {"WDOF27": [_tick(start + 15, last=5640.0, volume_real=10,
                                flags=ticks["WDOF27"][0]["flags"])],
               "DOLF27": [_tick(start + 15, last=5640.0, volume_real=10,
                                flags=ticks["DOLF27"][0]["flags"])]}
    all_ticks = {s: ticks[s] + closing[s] for s in ticks}
    cont_evidence = bound_evidence(all_ticks, start - 30, end)
    link = ContinuousShadowLink(
        _FakeMT5(all_ticks), mini="WDOF27", full="DOLF27",
        session_date="2026-12-15", evidence=cont_evidence,
        expected_evidence_sha256=canonical_sha256(cont_evidence))
    poll1 = link.poll(from_epoch=start - 30, to_epoch=start + 10,
                      query_clock_basis="fixture_rotulo_declarado")
    check(not poll1["candidates_emitted_this_poll"]
          and poll1["evidence_details"]["aggressor"]
          == "vinculo_hashes_lote_divergente",
          "continuo poll1 lote parcial sem liberar features")
    poll2 = link.poll(from_epoch=start, to_epoch=end,
                      query_clock_basis="fixture_rotulo_declarado")
    check(len(poll2["candidates_emitted_this_poll"]) == 1
          and poll2["candidates_emitted_this_poll"][0]["record"]["reason"]
          == "modelo_ausente_sem_pin"
          and poll2["poll_diag"]["WDOF27"]["duplicates"] == 2,
          "continuo candidato apos fechamento dedupe sobreposicao")
    poll3 = link.poll(from_epoch=start, to_epoch=end,
                      query_clock_basis="fixture_rotulo_declarado")
    check(not poll3["candidates_emitted_this_poll"]
          and poll3["candidates_emitted_total"] == 1
          and poll3["duplicates_discarded_total"] >= 8
          and poll3["shadow"]["counters"]["candidates"] == 1,
          "continuo nao reprocessa candidato")
    # Buffer limitado por retencao + tick tardio contado/bloqueia.
    far = {"WDOF27": ticks["WDOF27"] + [
               _tick(start + 400, last=5640.0, volume_real=10,
                     flags=ticks["WDOF27"][0]["flags"])],
           "DOLF27": ticks["DOLF27"] + [
               _tick(start + 400, last=5640.0, volume_real=10,
                     flags=ticks["DOLF27"][0]["flags"])]}
    link2 = ContinuousShadowLink(_FakeMT5(far), mini="WDOF27",
                                 full="DOLF27", session_date="2026-12-15",
                                 retention_s=120)
    link2.poll(from_epoch=start - 30, to_epoch=start + 10,
               query_clock_basis="fixture_rotulo_declarado")
    pruned_poll = link2.poll(from_epoch=start, to_epoch=start + 500,
                             query_clock_basis="fixture_rotulo_declarado")
    check(pruned_poll["pruned_ticks_total"] > 0
          and pruned_poll["buffer_sizes"]["WDOF27"] == 1,
          "buffer limitado por retencao")
    # Reconexao: coletor falha uma vez, initialize chamado, sem reprocessar.
    class _FlakyMT5(_FakeMT5):
        def __init__(self, ticks_by_symbol):
            super().__init__(ticks_by_symbol)
            self.failures = 1

        def copy_ticks_range(self, symbol, date_from, date_to, flags):
            if self.failures:
                self.failures -= 1
                return None
            return super().copy_ticks_range(symbol, date_from, date_to,
                                            flags)
    flaky = _FlakyMT5(ticks)
    link3 = ContinuousShadowLink(flaky, mini="WDOF27", full="DOLF27",
                                 session_date="2026-12-15")
    fail_poll = link3.poll(from_epoch=start - 30, to_epoch=end,
                           query_clock_basis="fixture_rotulo_declarado")
    ok_poll = link3.poll(from_epoch=start - 30, to_epoch=end,
                         query_clock_basis="fixture_rotulo_declarado")
    check(fail_poll["exact_reason_not_inferring"]
          == "erro_coletor:WDOF27"
          and fail_poll["reconnects_total"] == 1
          and ok_poll["buffer_sizes"]["WDOF27"] == 6,
          "reconexao sem perder watermark")

    # 9) Sem superficie de ordem.
    for name in ("order_send", "order_check", "buy", "sell", "submit"):
        check(name not in globals(), f"sem superficie {name}")
    print(f"qf_mt5_shadow_link self-test: {n}/{n} OK "
          "(fixture rotulada, sem terminal/dado real, sem ordens)")
    return n


def _load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8")) if path else None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--collect", action="store_true",
                        help="coleta somente leitura no terminal MT5 logado")
    parser.add_argument("--mini", default="WDOF27")
    parser.add_argument("--full", default="DOLF27")
    parser.add_argument("--from-epoch", type=int)
    parser.add_argument("--to-epoch", type=int)
    parser.add_argument("--query-clock-basis",
                        help="base declarada da janela (sem correcao)")
    parser.add_argument("--session-date", help="AAAA-MM-DD America/Sao_Paulo")
    parser.add_argument("--arm", default="paired_extended",
                        choices=sorted(ARM_FEATURES))
    parser.add_argument("--profit-reference-json", type=Path)
    parser.add_argument("--evidence-json", type=Path)
    parser.add_argument("--expected-evidence-sha256")
    parser.add_argument("--model-manifest-json", type=Path)
    parser.add_argument("--expected-model-pin")
    parser.add_argument("--book-snapshots", type=int, default=1)
    parser.add_argument("--volume-tolerance", type=float, default=1e-9)
    parser.add_argument("--time-tolerance-ms", type=int, default=0)
    parser.add_argument("--continuous-polls", type=int, default=0,
                        help=">0: ligacao continua com watermarks/buffers")
    parser.add_argument("--poll-step-epoch", type=int, default=60,
                        help="avanco da janela por poll (s)")
    parser.add_argument("--overlap-epoch", type=int, default=30,
                        help="sobreposicao entre polls p/ dedupe (s)")
    parser.add_argument("--poll-interval-s", type=float, default=0.0,
                        help="espera entre polls (s); 0 = sem espera")
    parser.add_argument("--retention-s", type=int, default=300,
                        help="retencao do buffer atras do watermark (s)")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.collect:
        self_test()
        sys.exit(0)
    if not (args.from_epoch and args.to_epoch and args.query_clock_basis
            and args.session_date):
        parser.error("--collect exige --from-epoch/--to-epoch/"
                     "--query-clock-basis/--session-date")
    model_manifest = None
    if args.model_manifest_json:
        if not args.expected_model_pin:
            parser.error("modelo exige --expected-model-pin externo")
        model_manifest = load_classifier_manifest(
            _load_json(args.model_manifest_json), args.expected_model_pin)
        if model_manifest.get("arm") != args.arm:
            parser.error("braco do modelo diverge de --arm")
    import MetaTrader5 as mt5  # somente no ambiente do terminal (Azure)
    if not mt5.initialize():
        print(json.dumps({"status": "blocked",
                          "exact_reason_not_inferring":
                              f"mt5_initialize_falhou:{mt5.last_error()}"},
                         ensure_ascii=False))
        sys.exit(2)
    try:
        if args.continuous_polls:
            if args.poll_step_epoch <= 0 or args.overlap_epoch < 0 \
                    or args.overlap_epoch >= args.to_epoch - args.from_epoch:
                parser.error("poll-step/overlap invalidos")
            link = ContinuousShadowLink(
                mt5, mini=args.mini, full=args.full,
                session_date=args.session_date, arm=args.arm,
                model_manifest=model_manifest,
                retention_s=args.retention_s,
                evidence=_load_json(args.evidence_json),
                expected_evidence_sha256=args.expected_evidence_sha256,
                profit_reference=_load_json(args.profit_reference_json))
            polls, window_from, window_to = [], args.from_epoch, args.to_epoch
            for i in range(args.continuous_polls):
                polls.append(link.poll(
                    from_epoch=window_from, to_epoch=window_to,
                    query_clock_basis=args.query_clock_basis))
                window_from = window_to - args.overlap_epoch
                window_to += args.poll_step_epoch
                if args.poll_interval_s and i + 1 < args.continuous_polls:
                    time.sleep(args.poll_interval_s)
            report = {"continuous": True, "polls": polls,
                      "order_permission": False}
        else:
            report = run_link(
                mt5, mini=args.mini, full=args.full,
                from_epoch=args.from_epoch, to_epoch=args.to_epoch,
                query_clock_basis=args.query_clock_basis,
                session_date=args.session_date, arm=args.arm,
                profit_reference=_load_json(args.profit_reference_json),
                evidence=_load_json(args.evidence_json),
                expected_evidence_sha256=args.expected_evidence_sha256,
                model_manifest=model_manifest,
                book_snapshots=args.book_snapshots,
                volume_tolerance=args.volume_tolerance,
                time_tolerance_ms=args.time_tolerance_ms)
    finally:
        mt5.shutdown()
    text = json.dumps(report, indent=2, ensure_ascii=False, default=str)
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    print(text)
