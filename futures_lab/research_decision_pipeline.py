"""Paper-only decision trace. Explanations describe rules, not causal market effects."""
from .research_expert_router import route_expert
from .research_adversarial_gate import critique

def explain_decision(evidence, experts, inputs, *, symbol, state, as_of_ns,
                     observed_ns, max_age_ns, min_trades, max_drawdown,
                     flow_policy, model_decision, min_agreement,
                     risk_halted, review_required):
    proposal=route_expert(evidence,experts,symbol=symbol,state=state,
        as_of_ns=as_of_ns,min_trades=min_trades,max_drawdown=max_drawdown)
    verdict=critique(proposal,inputs,flow_policy=flow_policy,
        model_decision=model_decision,min_agreement=min_agreement,
        as_of_ns=as_of_ns,observed_ns=observed_ns,max_age_ns=max_age_ns,
        risk_halted=risk_halted,review_required=review_required)
    return dict(schema="decision_trace_v1",symbol=symbol,as_of_ns=as_of_ns,
        observed_ns=observed_ns,state=list(state) if state is not None else None,
        expert=proposal["expert"],proposal=proposal["direction"],
        routing_reason=proposal["reason"],
        model_direction=None if model_decision is None else model_decision.direction,
        agreement=None if model_decision is None else str(model_decision.agreement),
        inputs=[None if x is None else str(x) for x in inputs],
        risk_halted=risk_halted,review_required=review_required,
        reasons=list(verdict["reasons"]),direction=verdict["direction"],
        paper_candidate=verdict["paper_candidate"],mode="PAPER_ONLY",
        live_approved=False)
