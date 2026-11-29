"""Diagnostic field coverage for a selected observed instrument."""
from collections import Counter
from decimal import Decimal

class TradeEvidence:
    def __init__(self,security_id,*,entry_type="2"):
        if type(security_id) is not int or security_id<=0:
            raise ValueError("Invalid security ID")
        self.security_id=security_id
        self.entry_type=entry_type
        self.count=0
        self.actions=Counter()
        self.missing=Counter()
        self.ids=set()
        self.repeated_ids=0
        self.invalid_price=0
        self.invalid_quantity=0

    def ingest(self,sequence,template_id,message):
        if template_id!=158:
            return
        for e in message["MDEntries"]:
            if e.get("SecurityID")!=self.security_id or e.get("MDEntryType")!=self.entry_type:
                continue
            self.count+=1
            action=e.get("MDUpdateAction")
            if action is not None and type(action) is not int:
                raise ValueError("Invalid action type")
            self.actions[str(action)]+=1
            for field in ("TradeID","MDEntryPx","MDEntrySize","MDEntryTime","MDEntryDate"):
                if e.get(field) is None:
                    self.missing[field]+=1
            tid=e.get("TradeID")
            if tid is not None:
                if type(tid) not in (int,str):
                    raise ValueError("Invalid ID type")
                if tid in self.ids:
                    self.repeated_ids+=1
                else:
                    if len(self.ids)>=100000:
                        raise ValueError("ID capacity exceeded")
                    self.ids.add(tid)
            price=e.get("MDEntryPx")
            if not isinstance(price,Decimal) or not price.is_finite() or price<=0:
                self.invalid_price+=1
            qty=e.get("MDEntrySize")
            if type(qty) is not int or qty<=0:
                self.invalid_quantity+=1

    def report(self):
        return dict(security_id=self.security_id,entry_type=self.entry_type,events=self.count,
                    actions=dict(self.actions),missing=dict(self.missing),distinct_ids=len(self.ids),
                    repeated_ids=self.repeated_ids,invalid_price=self.invalid_price,
                    invalid_quantity=self.invalid_quantity,training_approved=False)
