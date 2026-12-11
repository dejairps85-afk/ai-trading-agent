"""Review externally evaluated candidates; never promotes or deploys."""
from .research_capture_challenger import compare_capture_models


def review_adaptive_candidate(cycle, report, champion, challenger, *,
                              holdout_start_ns, review_as_of_ns, **policy):
    base=dict(mode="PAPER_ONLY",training_approved=False,
              deployment_approved=False,live_approved=False)
    research=cycle.get("research",{})
    if (cycle.get("status")!="offline_research_completed"
            or research.get("status")!="candidate_trained"
            or cycle.get("candidate") is None):
        return dict(base,status="no_candidate",screen_passed=False)
    for key in ("capture_sha256","template_sha256"):
        if not report.get(key) or research.get(key)!=report[key]:
            raise ValueError("Candidate capture mismatch")
    if (type(holdout_start_ns) is not int or type(review_as_of_ns) is not int
            or not 0<=holdout_start_ns<review_as_of_ns):
        raise ValueError("Invalid review chronology")
    for evaluation in (champion,challenger):
        if (evaluation.test_start_ns<holdout_start_ns
                or evaluation.train_end_ns>=holdout_start_ns
                or evaluation.test_end_ns>review_as_of_ns):
            raise ValueError("Evaluation outside independent holdout")
    result=compare_capture_models(report,champion,challenger,**policy)
    return dict(result,**base,status="review_only")
