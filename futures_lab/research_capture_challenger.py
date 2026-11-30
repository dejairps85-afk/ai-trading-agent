"""Capture-bound comparison of offline model evaluations."""
from .research_capture_gate import screen_capture
from .research_learning_gate import screen_challenger


def compare_capture_models(report, champion, challenger, **policy):
    gate = screen_capture(report)
    if not gate["eligible_for_review"]:
        return dict(gate, screen_passed=False, deployment_approved=False)
    dataset_id = report["capture_sha256"] + ":" + report["template_sha256"]
    if any(e.dataset_id != dataset_id for e in (champion, challenger)):
        raise ValueError("Evaluation dataset does not match reviewed capture")
    result = screen_challenger(champion, challenger, **policy)
    return dict(result, dataset_id=dataset_id, eligible_for_review=True)
