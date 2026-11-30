"""Conditional offline retraining; no automatic promotion or live trading."""
from .research_identity_store import IdentityStore
from .research_learning_monitor import monitor_learning
from .research_capture_retrain import capture_retrain
from .research_capture_gate import screen_capture


def adaptive_retrain(store, report, rows, *, metadata, model, symbol,
                     cutoff_ns, window, min_decline, split_options, min_samples):
    if metadata.get("symbol") != symbol:
        raise ValueError("Monitoring contract mismatch")
    view = IdentityStore.from_metadata(store, metadata={model: metadata})
    monitor = monitor_learning(view, symbol=symbol, model=model,
        cutoff_ns=cutoff_ns, window=window, min_decline=min_decline)
    base = dict(monitor=monitor, research_identity=view.identities[model],
                mode="PAPER_ONLY", training_approved=False,
                deployment_approved=False, live_approved=False)
    if not monitor["retrain_requested"]:
        return dict(base, status="no_retrain_requested", candidate=None)
    gate = screen_capture(report)
    if not gate["eligible_for_review"]:
        return dict(base, status="capture_rejected", gate=gate, candidate=None)
    test_start = split_options.get("test_start")
    if type(test_start) is not int or type(cutoff_ns) is not int or test_start > cutoff_ns:
        raise ValueError("Training cutoff exceeds monitoring time")
    result = capture_retrain(report, rows, symbol=symbol,
        split_options=split_options, min_samples=min_samples)
    return dict(base, status="offline_research_completed",
                candidate=result.get("candidate"), research=result)
