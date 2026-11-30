"""Compare frozen predictions under predefined execution stress."""
from decimal import Decimal
from .research_capture_gate import screen_capture
from .research_verified_replay import verified_replay


def paired_stress(report, samples, quotes, scenarios, *, champion, challenger,
                  replay_options, **options):
    gate=screen_capture(report)
    if not gate["eligible_for_review"]:
        return dict(gate,screen_passed=False,deployment_approved=False)
    scenarios=tuple(scenarios)
    if not 1<=len(scenarios)<=20:
        raise ValueError("Invalid scenario count")
    names={"baseline"}
    for s in scenarios:
        if not isinstance(s.name,str) or not s.name.strip() or s.name in names:
            raise ValueError("Invalid scenario name")
        names.add(s.name)
        if any(type(v) is not int or v<0 for v in
               (s.extra_latency_ns,s.extra_slippage_ticks)):
            raise ValueError("Invalid stress increment")
        if not isinstance(s.extra_fee_per_side,Decimal) or not s.extra_fee_per_side.is_finite() or s.extra_fee_per_side<0:
            raise ValueError("Invalid stress fee")
    samples,quotes=tuple(samples),tuple(quotes)
    def freeze(model):
        digest,predict=model
        predictions={}
        for s in samples:
            key=tuple(s.inputs)
            if key not in predictions:
                predictions[key]=predict(key)
        return digest,lambda inputs:predictions[tuple(inputs)]
    a,b=freeze(champion),freeze(challenger)
    def run(settings):
        return verified_replay(report,samples,quotes,champion=a,challenger=b,
                               replay_options=settings,**options)
    results={"baseline":run(dict(replay_options))}
    for s in scenarios:
        settings=dict(replay_options)
        settings["latency_ns"]+=s.extra_latency_ns
        settings["slippage_ticks"]+=s.extra_slippage_ticks
        settings["fee_per_side"]+=s.extra_fee_per_side
        results[s.name]=run(settings)
    failed=tuple(name for name,r in results.items() if not r["screen_passed"])
    return dict(scenarios=results,failed_scenarios=failed,screen_passed=not failed,
                mode="PAPER_ONLY",training_approved=False,
                deployment_approved=False,live_approved=False)
