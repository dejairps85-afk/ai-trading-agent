"""Offline single-round-trip replay. Hypothetical fills, not execution evidence."""
from dataclasses import dataclass
from decimal import Decimal
from .research_market_state import market_state
from .research_q_agent import QAgent
from .research_reward import trade_reward

@dataclass(frozen=True)
class ReplayRow:
    snapshot: dict
    entry_ticks: int
    future_ticks: tuple
    end_ns: int

def replay(rows, *, symbol, split_ns, cutoff_ns, policy, tick_value, round_trip_cost, risk_penalty, guard=None, adaptive=False, recovery=None):
    if type(split_ns) is not int or type(cutoff_ns) is not int or not 0<split_ns<cutoff_ns:
        raise ValueError("Invalid split")
    if type(adaptive) is not bool:
        raise ValueError("Invalid adaptive flag")
    if recovery is not None and (guard is None or not adaptive):
        raise ValueError("Recovery requires guarded adaptive replay")
    agent=QAgent()
    train=[]
    test=[]
    previous=-1
    for row in rows:
        t=row.snapshot["as_of_ns"]
        if row.snapshot["symbol"]!=symbol or type(t) is not int or type(row.end_ns) is not int or not previous<t<row.end_ns:
            raise ValueError("Mixed, overlapping or unordered replay")
        previous=row.end_ns
        if not row.future_ticks or any(type(p) is not int or p<=0 for p in row.future_ticks):
            raise ValueError("Invalid future path")
        if row.end_ns>=cutoff_ns:
            continue
        state=market_state(row.snapshot,last_price_ticks=row.entry_ticks,policy=policy)
        if state is None:
            continue
        if row.end_ns<split_ns:
            train.append((state,row))
        elif t>=split_ns:
            test.append((state,row))
    def outcome(row,action):
        moves=[p-row.entry_ticks for p in row.future_ticks]
        return trade_reward(action=action,move_ticks=moves[-1],tick_value=tick_value,
            quantity=1,round_trip_cost=round_trip_cost,
            adverse_ticks=max([0]+[-action*m for m in moves]),risk_penalty=risk_penalty)
    for state,row in train:
        for action in agent.actions:
            agent.update(state,action,outcome(row,action)["reward"],state,terminal=True)
    net=Decimal(0)
    reward=Decimal(0)
    trades=0
    blocked=0
    shadow_trades=0
    shadow_net=Decimal(0)
    recovery_reviews=0
    for state,row in test:
        if guard is not None and guard.halted:
            blocked+=1
            if recovery is not None:
                shadow_action=agent.decide(state)
                shadow_result=outcome(row,shadow_action)
                shadow_trades+=int(shadow_action!=0)
                shadow_net+=shadow_result["net"]
                review=recovery.observe(net=shadow_result["net"],observed_ns=row.end_ns,direction=shadow_action)
                recovery_reviews+=int(review["review_requested"])
            if adaptive:
                for candidate in agent.actions:
                    agent.update(state,candidate,outcome(row,candidate)["reward"],state,terminal=True)
            continue
        action=agent.decide(state)
        r=outcome(row,action)
        net+=r["net"]
        reward+=r["reward"]
        trades+=int(action!=0)
        if guard is not None and action!=0:
            guard.observe(net=r["net"],observed_ns=row.end_ns)
        if adaptive:
            for candidate in agent.actions:
                agent.update(state,candidate,outcome(row,candidate)["reward"],state,terminal=True)
    return dict(status="evaluated" if train and test else "insufficient_data",
        train_count=len(train),test_count=len(test),blocked=blocked,trades=trades,net=net,reward=reward,
        shadow_trades=shadow_trades,shadow_net=shadow_net,recovery_reviews=recovery_reviews,
        flat_baseline=Decimal(0),mode="PAPER_ONLY",live_approved=False)
