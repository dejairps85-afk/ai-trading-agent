"""Research orchestration: persist decisions before accepting simulated outcomes."""
import hashlib
import json
from decimal import Decimal
from .research_decision_pipeline import explain_decision

class ResearchOrchestrator:
    def __init__(self,store,*,model_id):
        if not isinstance(model_id,str) or not model_id.strip():
            raise ValueError("Explicit model version required")
        self.store=store
        self.model_id=model_id

    def observe(self,evidence,experts,inputs,**context):
        trace=explain_decision(evidence,experts,tuple(inputs),**context)
        identity=json.dumps([self.model_id,trace["symbol"],trace["as_of_ns"]],
                            separators=(",",":"))
        key=hashlib.sha256(identity.encode()).hexdigest()
        self.store.record(id=key,symbol=trace["symbol"],model=self.model_id,
            decision_ns=trace["as_of_ns"],features=trace,
            direction=trace["direction"] if trace["paper_candidate"] else 0)
        return dict(trace,experience_id=key)

    def settle(self,*,experience_id,observed_ns,net):
        if not isinstance(net,Decimal) or not net.is_finite():
            raise ValueError("Invalid simulated net")
        with self.store.db:
            row=self.store.db.execute("SELECT model,direction FROM decisions WHERE id=?",
                                      (experience_id,)).fetchone()
            if row is None or row[0]!=self.model_id:
                raise ValueError("Unknown model experience")
            if row[1]==0 and net!=0:
                raise ValueError("Abstention cannot have trading PnL")
            self.store.resolve(id=experience_id,observed_ns=observed_ns,net=net)
        return dict(mode="PAPER_ONLY",live_approved=False)
