"""Offline challenger research; never deploys or authorizes live trading."""
from .research_capture_review import review_capture_samples
from .research_retrain_cycle import retrain_cycle


def capture_retrain(report, rows, *, symbol, split_options, min_samples):
    review = review_capture_samples(report, rows, **split_options)
    if review["status"] == "capture_rejected":
        return dict(review, candidate=None, deployment_approved=False)
    partitions = review["partitions"]
    # Holdout is never supplied to the fitting routine.
    samples = partitions["train"] + partitions["validation"]
    if any(s.symbol != symbol for s in samples + partitions["test"]):
        raise ValueError("Mixed contract samples")
    result = retrain_cycle(
        samples, symbol=symbol,
        validation_start_ns=split_options["validation_start"],
        cutoff_ns=split_options["test_start"],
        min_samples=min_samples,
        embargo_ns=split_options.get("embargo_ns", 0))
    # Evaluate the frozen candidate only after fitting; never tune on holdout.
    candidate = result.get("candidate")
    holdout = partitions["test"]
    evaluation = dict(holdout_status="not_evaluated")
    if candidate is not None and holdout:
        predictions = [candidate.decide(sample.inputs).direction for sample in holdout]
        signals = sum(p in (-1, 1) for p in predictions)
        correct = sum(p in (-1, 1) and p == sample.target
                      for p, sample in zip(predictions, holdout))
        evaluation = dict(holdout_status="evaluated", holdout_signals=signals,
                          holdout_correct=correct,
                          holdout_directional_accuracy=correct / signals if signals else None)
    return dict(result, **evaluation, capture_sha256=report["capture_sha256"],
                template_sha256=report["template_sha256"],
                holdout_count=len(partitions["test"]),
                training_approved=False, deployment_approved=False,
                live_approved=False)
