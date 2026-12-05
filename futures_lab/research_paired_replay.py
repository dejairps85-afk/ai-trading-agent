"""Paired offline financial replay, not evidence of model artifact authenticity."""
from .research_signal_replay import replay_signals
from .research_learning_gate import Evaluation, screen_challenger


def paired_replay(samples, quotes, *, champion, challenger, dataset_id,
                  test_start_ns, test_end_ns, train_end_ns, replay_options,
                  comparison_policy):
    if not 0 <= train_end_ns < test_start_ns < test_end_ns:
        raise ValueError("Invalid chronology")
    samples=tuple(samples)
    quotes=tuple(quotes)
    if not samples or not quotes:
        raise ValueError("Missing replay data")
    if any(not test_start_ns <= s.start_ns < s.end_ns < test_end_ns
           for s in samples):
        raise ValueError("Sample outside holdout")
    if any(not test_start_ns <= q.timestamp_ns < test_end_ns for q in quotes):
        raise ValueError("Quote outside holdout")
    if len({s.symbol for s in samples}|{q.symbol for q in quotes})!=1:
        raise ValueError("Mixed contracts")
    def run(model):
        model_id,predict=model
        signals=tuple((s,predict(tuple(s.inputs))) for s in samples)
        result=replay_signals(signals,quotes,**replay_options)
        trades=sum(r["status"]=="closed" for r in result["reports"])
        evaluation=Evaluation(model_id,dataset_id,test_start_ns,test_end_ns,
            train_end_ns,trades,result["realized_equity"]-replay_options["initial_equity"],
            result["realized_drawdown"])
        return evaluation,result
    a,ar=run(champion)
    b,br=run(challenger)
    screen=screen_challenger(a,b,**comparison_policy)
    if ar["halt"] or br["halt"]:
        screen=dict(screen,screen_passed=False,
                    reasons=screen["reasons"]+("replay_halted",))
    return dict(screen,champion=a,challenger=b,champion_replay=ar,
                challenger_replay=br)
