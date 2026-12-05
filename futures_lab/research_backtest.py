"""Synthetic research backtest with reserved final holdout."""
from fractions import Fraction
from .research_walk_forward import walk_forward
from .research_ensemble import fit_ensemble
from .research_selective import selective_metrics
from .research_signal_replay import replay_signals
from .research_financial_report import financial_report
from .research_stress import stress_test

def backtest(samples,quotes,*,start_ns,stop_ns,train_ns,test_ns,holdout_start_ns,embargo_ns=0,min_agreement=Fraction(3,4),stress_scenarios=(),**execution):
    if type(holdout_start_ns) is not int or stop_ns>holdout_start_ns:
        raise ValueError("Holdout boundary violated")
    rows=[dict(symbol=s.symbol,start_ns=s.start_ns,end_ns=s.end_ns,label_end_ns=s.label_end_ns,sample=s) for s in samples if s.start_ns<stop_ns and s.label_end_ns<=stop_ns]
    if len({r["symbol"] for r in rows})!=1:
        raise ValueError("One contract required")
    folds=walk_forward(rows,start_ns=start_ns,stop_ns=stop_ns,train_ns=train_ns,test_ns=test_ns,embargo_ns=embargo_ns,max_folds=100)
    signals=[]
    for fold in folds:
        model=fit_ensemble(r["sample"] for r in fold.train)
        for r in fold.test:
            s=r["sample"]
            signals.append((s,model.decide(s.inputs,min_agreement=min_agreement).direction))
    metrics=selective_metrics((s.target for s,_ in signals),(d for _,d in signals))
    # No quote at or beyond the reserved holdout may affect execution.
    bounded_quotes=tuple(q for q in quotes if start_ns<=q.timestamp_ns<stop_ns)
    replay=replay_signals(signals,bounded_quotes,**execution)
    scenarios=tuple(stress_scenarios)
    stress=stress_test(signals,bounded_quotes,scenarios,**execution) if scenarios else None
    return dict(stress=stress,classification=metrics,replay=replay,financial=financial_report(replay,initial_equity=execution['initial_equity']),fold_count=len(folds),final_test_used=False,training_approved=False,mode="PAPER_ONLY")
