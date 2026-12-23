"""Attach causal coverage checks to the MT5 producer before inference.

No broker calls. A caller must supply documented coverage evidence; a tick,
empty query, or local clock is not that evidence. Each record is handled
once by the producer. Start with a fresh prospective journal.
"""
from dataclasses import dataclass, field
from math import isfinite

from qf_dol_watermark import CoverageProof, evaluate
from qf_feed_supervisor import FeedSupervisor, GlobalHealth, ModelSpec, SymbolHealth


@dataclass(frozen=True)
class CoverageSnapshot:
    global_health: GlobalHealth
    proofs: dict = field(default_factory=dict)
    ticks: dict = field(default_factory=dict)
    latest_event_msc: dict = field(default_factory=dict)
    evidence_status: str = None
    evidence_reason: str = None


def install_feed_gate(runner, *, model_dependencies, snapshot,
                      warmup_checks=3):
    """Wrap the exact record hook called by Mt5ShadowRunner.poll().

    snapshot(cutoff_msc, decision_msc) must return provenance-backed
    evidence available as of decision_msc, using the independently
    verified UTC timebase, including per-symbol recent tick timestamps.
    """
    if runner.prospective is not True:
        raise ValueError("prospective_runner_required")
    if getattr(runner, "_qf_feed_gate_installed", False):
        raise ValueError("feed_gate_already_installed")
    if set(model_dependencies) != set(runner.models) or any(
        not deps or not set(deps) <= {runner.mini, runner.full}
        for deps in model_dependencies.values()
    ):
        raise ValueError("explicit_dependencies_required_for_every_model")
    models = [ModelSpec(name, tuple(deps))
              for name, deps in model_dependencies.items()]
    symbols = {symbol for model in models for symbol in model.depends_on}
    supervisor = FeedSupervisor(models, warmup_checks=warmup_checks)
    original = runner._closed_bin_records
    prior_segment = runner.connection_segment
    snapshot_cache = {}
    prechecked = set()

    def note_precheck(cutoff, started, completed, view, error=None):
        status = (view.evidence_status if isinstance(view, CoverageSnapshot)
                  else "exception" if error else "invalid_snapshot")
        reason = (view.evidence_reason if isinstance(view, CoverageSnapshot)
                  else error)
        if not hasattr(runner, "funnel"):
            runner.funnel = {}
        metric = runner.funnel.setdefault("precheck", {
            "calls": 0, "by_status": {}, "by_reason": {},
            "cutoff_attempts": {}, "recent": []})
        metric["calls"] += 1
        metric["by_status"][status] = metric["by_status"].get(status, 0) + 1
        if reason:
            category = str(reason).split(":", 1)[0]
            metric["by_reason"][category] = \
                metric["by_reason"].get(category, 0) + 1
        key = str(cutoff)
        attempts = metric["cutoff_attempts"]
        if key not in attempts and len(attempts) >= 64:
            del attempts[next(iter(attempts))]
            metric["cutoff_attempts_evicted"] = \
                metric.get("cutoff_attempts_evicted", 0) + 1
        attempts[key] = attempts.get(key, 0) + 1
        event = {"cutoff_msc": cutoff, "attempt": attempts[key],
                 "started_msc": int(started * 1000),
                 "completed_msc": int(completed * 1000),
                 "duration_ms": (completed-started)*1000,
                 "before_target": completed*1000 < cutoff+1000,
                 "status": status, "reason": reason}
        metric["latest"] = event
        metric["recent"].append(event)
        del metric["recent"][:-100]
        if reason:
            journal = getattr(runner, "journal", None)
            if journal is not None and hasattr(journal, "append"):
                journal.append({
                    "type": "precheck_diagnostic",
                    "cutoff_msc": cutoff,
                    "status": status,
                    "reason": category,
                    "detail": str(reason)[:4096],
                    "duration_ms": event["duration_ms"],
                    "before_target": event["before_target"],
                })


    def checked():
        nonlocal supervisor, prior_segment
        # The independent witness may prove a closed interval before a sparse
        # contract emits its next tick.  Ask for that proof first so the
        # producer does not confuse "no later trade" with "bin still open".
        pre_now = runner.clock()
        pre_cutoff_ms = (int(pre_now) // 10) * 10000
        if (getattr(snapshot, "supports_preclosure", False) is True
                and pre_cutoff_ms not in prechecked
                and pre_cutoff_ms <= int(pre_now * 1000) < pre_cutoff_ms + 1000):
            pre_error = None
            try:
                pre_view = snapshot(pre_cutoff_ms, int(pre_now * 1000))
            except (AttributeError, KeyError, TypeError, ValueError,
                    RuntimeError, OSError) as exc:
                pre_view = None
                pre_error = type(exc).__name__ + ":" + str(exc)
            pre_completed = runner.clock()
            note_precheck(pre_cutoff_ms, pre_now, pre_completed,
                          pre_view, pre_error)
            if isinstance(pre_view, CoverageSnapshot) and \
                    pre_view.evidence_status in ("warmup", "ready"):
                prechecked.add(pre_cutoff_ms)
                snapshot_cache[pre_cutoff_ms] = pre_view
                if pre_view.evidence_status == "ready" and all(
                    s in pre_view.proofs for s in symbols
                ):
                    proven = getattr(runner, "proven_closed_until_msc", {})
                    updated = dict(proven)
                    updated.update({s: pre_cutoff_ms for s in symbols})
                    runner.proven_closed_until_msc = updated
        records = original()
        if runner.connection_segment != prior_segment:
            # Do not grant a reconnect a clean ACTIVE state.
            supervisor.evaluate(0, {
                s: SymbolHealth(s, 0, False, False, "new_connection_segment", None)
                for s in symbols
            }, GlobalHealth(connection_ok=False))
            prior_segment = runner.connection_segment
        for record in records:
            reasons = {}
            timing = {}
            try:
                now = runner.clock()
                cutoff = record["feature_cutoff_epoch"]
                target = record["target_start_epoch"]
                timing = {
                    "gate_started_at_epoch": now,
                    "delay_from_cutoff_s": now - cutoff,
                    "margin_to_target_start_s": target - now,
                    "snapshot_started_at_epoch": None,
                    "snapshot_completed_at_epoch": None,
                    "snapshot_duration_ms": None,
                }
                if not all(isfinite(t) for t in (now, cutoff, target)):
                    raise ValueError("invalid_timestamps")
                now_ms, cutoff_ms = int(now * 1000), int(cutoff * 1000)
                if not cutoff <= now < target:
                    supervisor.evaluate(now_ms, {}, GlobalHealth(clock_ok=False))
                    reasons = {m.name: "outside_causal_window" for m in models}
                else:
                    snapshot_started = runner.clock()
                    timing["snapshot_started_at_epoch"] = snapshot_started
                    view = snapshot_cache.get(cutoff_ms)
                    if view is None:
                        view = snapshot(cutoff_ms, now_ms)
                    snapshot_completed = runner.clock()
                    timing["snapshot_completed_at_epoch"] = snapshot_completed
                    timing["snapshot_duration_ms"] = (
                        snapshot_completed - snapshot_started) * 1000
                    if not isinstance(view, CoverageSnapshot) or not isinstance(
                        view.global_health, GlobalHealth
                    ):
                        raise ValueError("invalid_coverage_snapshot")
                    health = {}
                    for symbol in symbols:
                        proof = view.proofs.get(symbol)
                        if proof is not None and (
                            not isinstance(proof, CoverageProof)
                            or type(proof.covered_until_msc) is not int
                            or type(proof.received_msc) is not int
                            or not 0 < proof.covered_until_msc <= proof.received_msc
                            or not proof.source
                            or proof.guarantee_documented is not True
                        ):
                            proof = None
                        wd = evaluate(symbol, cutoff_ms - 1, now_ms,
                                      view.ticks.get(symbol, ()), proof)
                        # Require coverage through the complete half-open bin.
                        if proof is not None and proof.covered_until_msc < cutoff_ms:
                            wd.ready, wd.reason = False, "coverage_gap_before_cutoff"
                        stamp = view.latest_event_msc.get(symbol)
                        fresh = type(stamp) is int and 0 <= now_ms - stamp <= 2000
                        good = wd.ready and fresh
                        health[symbol] = SymbolHealth(
                            symbol, proof.received_msc if good else now_ms,
                            fresh, wd.ready,
                            "stale_input" if wd.ready and not fresh else wd.reason,
                            proof.covered_until_msc if good else None)
                    for choice in supervisor.evaluate(now_ms, health, view.global_health):
                        if not choice.allowed:
                            reason = choice.reason
                            if reason == "global_connection_failure" and \
                                    view.evidence_reason:
                                reason += ":" + view.evidence_reason
                            reasons[choice.model] = reason
            except (AttributeError, KeyError, TypeError, ValueError, RuntimeError):
                supervisor.evaluate(0, {}, GlobalHealth(connection_ok=False))
                reasons = {m.name: "coverage_evidence_unavailable" for m in models}
            features = dict(record.get("features") or {})
            for model in reasons:
                features[model] = None
            record["features"] = features
            record["quality"] = dict(record.get("quality") or {},
                causal_timing=timing,
                feed_gate={name: {"allowed": name not in reasons,
                                  "reason": reasons.get(name, "ok")}
                           for name in model_dependencies})
        return records

    runner._closed_bin_records = checked
    runner._qf_feed_gate_installed = True
    return runner

