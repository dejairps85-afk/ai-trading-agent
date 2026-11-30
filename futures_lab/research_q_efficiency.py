"""Synthetic controls only: not evidence of market profitability."""
import json
from decimal import Decimal as D
from fractions import Fraction as F
from .research_q_replay import ReplayRow
from .research_market_state import StatePolicy
from .research_q_walkforward import walkforward
from .research_loss_guard import LossGuard

def benchmark():
    results={}
    for symbol,tick in (("WINZ26",D(1)),("WDOZ26",D(5))):
        for scenario in ("persistent","reversal","flat"):
            rows=[]
            for i in range(60):
                t=2*i+1
                s=dict(symbol=symbol,as_of_ns=t,last_trade_ns=t,
                    profile=dict(delta=6,total_volume=10,aggression_coverage=F(1),vwap_ticks=F(100)),
                    absorption=None)
                move=0 if scenario=="flat" else -10 if scenario=="reversal" and i>=20 else 10
                rows.append(ReplayRow(s,100,(100+move,),t+1))
            args=dict(windows=((41,81),(81,121)),
                costs=(D(2),D(5)),symbol=symbol,policy=StatePolicy(F(4,5),F(1,2),2,5),
                tick_value=tick,risk_penalty=D(0))
            results[symbol+":"+scenario]=walkforward(rows,**args)
            results[symbol+":"+scenario+":guarded"]=walkforward(rows,**args,
                guard_factory=lambda: LossGuard(max_consecutive_losses=3,max_drawdown=D(10000)))
            results[symbol+":"+scenario+":adaptive"]=walkforward(rows,**args,adaptive=True)
            results[symbol+":"+scenario+":hybrid"]=walkforward(rows,**args,adaptive=True,
                guard_factory=lambda: LossGuard(max_consecutive_losses=3,max_drawdown=D(10000)))
    return dict(source="SYNTHETIC",results=results,live_approved=False)

if __name__=="__main__":
    print(json.dumps(benchmark(),default=str,indent=2))
