"""Metadata-gated paired replay; does not authenticate supplied artifacts."""
from .research_capture_gate import screen_capture
from .research_identity import research_identity
from .research_paired_replay import paired_replay


def verified_replay(report, samples, quotes, *, symbol, champion, challenger,
                    feature_sha256, replay_options, **comparison):
    gate=screen_capture(report)
    if not gate["eligible_for_review"]:
        return dict(gate,screen_passed=False,deployment_approved=False)
    samples=tuple(samples)
    quotes=tuple(quotes)
    if any(s.symbol!=symbol for s in samples) or any(q.symbol!=symbol for q in quotes):
        raise ValueError("Replay contract mismatch")
    execution={k:v for k,v in replay_options.items()
               if k not in ("initial_equity","max_drawdown","max_quantity")}
    execution.setdefault("max_position_loss",None)
    def identify(model):
        digest,predict=model
        identity=research_identity(symbol=symbol,model_sha256=digest,
            capture_sha256=report["capture_sha256"],
            template_sha256=report["template_sha256"],
            feature_sha256=feature_sha256,execution=execution)
        return identity,predict
    result=paired_replay(samples,quotes,champion=identify(champion),
        challenger=identify(challenger),
        dataset_id=report["capture_sha256"]+":"+report["template_sha256"],
        replay_options=replay_options,**comparison)
    return dict(result,eligible_for_review=True,symbol=symbol,
                feature_sha256=feature_sha256,artifact_authenticity_verified=False)
