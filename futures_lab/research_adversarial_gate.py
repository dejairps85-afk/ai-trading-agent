"""Deterministic independent veto, not a learned adversarial model."""
from fractions import Fraction
from .research_flow_regime import classify_flow

def critique(proposal, inputs, *, flow_policy, model_decision, min_agreement,
             as_of_ns, observed_ns, max_age_ns, risk_halted, review_required):
    if any(type(v) is not int for v in (as_of_ns,observed_ns,max_age_ns)) or min(as_of_ns,observed_ns,max_age_ns)<0:
        raise ValueError("Invalid timing")
    if not isinstance(min_agreement,Fraction) or not Fraction(1,2)<min_agreement<=1:
        raise ValueError("Invalid agreement policy")
    if type(risk_halted) is not bool or type(review_required) is not bool:
        raise ValueError("Invalid safety flags")
    reasons=[]
    direction=proposal.get("direction")
    if type(direction) is not int or direction not in (-1,1) or not proposal.get("expert") or proposal.get("mode")!="PAPER_ONLY":
        reasons.append("no_valid_expert_proposal")
    if not 0<=as_of_ns-observed_ns<=max_age_ns:
        reasons.append("stale_or_future_data")
    regime=classify_flow(inputs,policy=flow_policy)
    expected={"buy_pressure":1,"sell_pressure":-1}.get(regime)
    if expected is None or expected!=direction:
        reasons.append("flow_not_supportive:"+regime)
    if model_decision is None or model_decision.direction!=direction or model_decision.agreement<min_agreement:
        reasons.append("independent_model_disagrees")
    if risk_halted:
        reasons.append("risk_halted")
    if review_required:
        reasons.append("learning_review_required")
    return dict(direction=None if reasons else direction,reasons=tuple(reasons),
        paper_candidate=not reasons,mode="PAPER_ONLY",live_approved=False)
