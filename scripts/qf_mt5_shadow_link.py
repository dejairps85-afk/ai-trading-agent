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
     relogio e completude vinculada ao par/janela. Sem isso, registra
     abstencao de janela no ShadowPipeline com o motivo exato e os
     estagios features/inferencia/decisao/risco/execucao ficam
     'nao_executada' (distinto de contagem zero de oportunidade).
  7. Sem modelo pinado / sem corte aprovado: mesmo com features, o
     ShadowPipeline abstem (modelo_ausente_sem_pin /
     nenhum_corte_aprovado). Nenhuma superficie de ordem existe aqui.

Evidencia externa (--evidence-json) esperada, com pin externo
(--expected-evidence-sha256 = SHA-256 do JSON canonico da evidencia,
fornecido por quem auditou, nao recalculado como prova de autoridade):
  {"aggressor":    {"source":..., "reference":..., "sha256":<hex64>,
                    "symbols":[mini,full],
                    "window_from_msc":..., "window_to_msc":...},
   "clock":        {..., "timestamp_basis":
                    "epoch_ms_utc" | "server_label_ms_as_sao_paulo_wall"},
   "completeness": {...}}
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
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from profit_rf_confidence import base, history
from profit_rf_pilot import END, START
from qf008_reproduction_entrypoint import ShadowPipeline
from qf008_reproduction_prep import ARM_FEATURES, load_classifier_manifest
from qf_mt5_readonly_adapter import (
    FLAG_BUY, FLAG_SELL, collect_book_snapshots, events_sha256,
    integrity_gate, integrity_report, parse_tick,
)

LINK_VERSION = "qf-mt5-shadow-link-v1"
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


def validate_evidence(evidence, expected_sha256, *, mini, full,
                      from_msc, to_msc):
    """Evidencia vinculada ao par/janela + pin externo; fail-closed."""
    status = {k: "ausente" for k in ("aggressor", "clock", "completeness")}
    if evidence is None:
        return status, None
    if not expected_sha256:
        return {k: "sem_pin_externo" for k in status}, None
    if canonical_sha256(evidence) != expected_sha256:
        return {k: "pin_externo_divergente" for k in status}, None
    basis = None
    for kind in status:
        item = evidence.get(kind) if isinstance(evidence, dict) else None
        ok = isinstance(item, dict) \
            and isinstance(item.get("source"), str) and item["source"] \
            and isinstance(item.get("reference"), str) and item["reference"] \
            and _HEX64.fullmatch(str(item.get("sha256", ""))) \
            and set(item.get("symbols") or ()) == {mini, full} \
            and isinstance(item.get("window_from_msc"), int) \
            and isinstance(item.get("window_to_msc"), int) \
            and item["window_from_msc"] <= from_msc \
            and item["window_to_msc"] >= to_msc
        if kind == "clock" and ok:
            basis = item.get("timestamp_basis")
            ok = basis in _TIMESTAMP_BASES
        status[kind] = "valida_vinculada_e_pinada" if ok \
            else "invalida_ou_nao_vinculada"
    if status["clock"] != "valida_vinculada_e_pinada":
        basis = None
    return status, basis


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
    evidence_status, basis = validate_evidence(
        evidence, expected_evidence_sha256, mini=mini, full=full,
        from_msc=from_msc, to_msc=to_msc)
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

    def copy_ticks_range(self, symbol, date_from, date_to, flags):
        self.calls.append(("copy_ticks_range", symbol))
        return list(self._ticks.get(symbol, ()))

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

    # 3) Evidencia pinada (fixture): features reais do bin, abstem modelo.
    evidence = {kind: {"source": "fixture-auditoria",
                       "reference": f"fixture-{kind}",
                       "sha256": "b" * 64,
                       "symbols": ["WDOF27", "DOLF27"],
                       "window_from_msc": (start - 30) * 1000,
                       "window_to_msc": end * 1000}
                for kind in ("aggressor", "clock", "completeness")}
    evidence["clock"]["timestamp_basis"] = \
        "server_label_ms_as_sao_paulo_wall"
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

    # 7) Sem superficie de ordem.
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
