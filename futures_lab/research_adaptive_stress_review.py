"""Review a trained adaptive candidate using independent paper stress replay."""
from .research_capture_gate import screen_capture
from .research_paired_stress import paired_stress


def adaptive_stress_review(cycle, report, samples, quotes, scenarios, *,
                           symbol, champion, candidate_digest, feature_sha256,
                           holdout_start_ns, review_as_of_ns, train_end_ns,
                           replay_options, comparison_policy):
    base=dict(mode="PAPER_ONLY",training_approved=False,
              deployment_approved=False,live_approved=False)
    research=cycle.get("research",{})
    candidate=cycle.get("candidate")
    if (cycle.get("status")!="offline_research_completed"
            or research.get("status")!="candidate_trained" or candidate is None):
        return dict(base,status="no_candidate",screen_passed=False)
    gate=screen_capture(report)
    if not gate["eligible_for_review"]:
        return dict(base,status="capture_rejected",screen_passed=False,gate=gate)
    for key in ("capture_sha256","template_sha256"):
        if research.get(key)!=report[key]:
            raise ValueError("Candidate capture mismatch")
    if any(type(v) is not int for v in
           (train_end_ns,holdout_start_ns,review_as_of_ns)):
        raise ValueError("Invalid chronology")
    if not 0<=train_end_ns<holdout_start_ns<review_as_of_ns:
        raise ValueError("Invalid chronology")
    result=paired_stress(report,samples,quotes,scenarios,symbol=symbol,
        champion=champion,
        challenger=(candidate_digest,lambda inputs:candidate.decide(inputs).direction),
        feature_sha256=feature_sha256,replay_options=replay_options,
        test_start_ns=holdout_start_ns,test_end_ns=review_as_of_ns,
        train_end_ns=train_end_ns,comparison_policy=comparison_policy)
    return dict(result,**base,status="review_only",
                artifact_authenticity_verified=False)
