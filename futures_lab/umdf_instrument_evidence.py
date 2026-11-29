"""Diagnostic inventory only; not a validated instrument catalog."""
from collections import Counter
import re

class InstrumentEvidence:
    def __init__(self):
        self.symbols={}
        self.entries=Counter()
        self.missing_id=0

    def ingest(self,sequence,template_id,message):
        if template_id==156:
            for entry in message["RelatedSym"]:
                sid,symbol=entry["SecurityID"],entry["Symbol"]
                if type(sid) is not int or sid<=0 or not isinstance(symbol,str):
                    raise ValueError("Invalid definition")
                if sid in self.symbols and self.symbols[sid]!=symbol:
                    raise ValueError("Conflicting definition")
                if sid not in self.symbols and len(self.symbols)>=100000:
                    raise ValueError("Definition limit")
                self.symbols[sid]=symbol
        elif template_id in (81,158):
            for entry in message["MDEntries"]:
                sid=entry.get("SecurityID")
                if type(sid) is not int or sid<=0:
                    self.missing_id+=1
                    continue
                if sid not in self.entries and len(self.entries)>=100000:
                    raise ValueError("Instrument limit")
                self.entries[sid]+=1

    def report(self):
        targets=[dict(security_id=sid,symbol=symbol,entries=self.entries[sid])
                 for sid,symbol in sorted(self.symbols.items())
                 if re.fullmatch(r"(WIN[GJMQVZ]|WDO[FGHJKMNQUVXZ])[0-9]{2}",symbol)]
        return dict(targets=targets,definitions=len(self.symbols),
                    unknown_entries=sum(n for sid,n in self.entries.items() if sid not in self.symbols),
                    missing_id=self.missing_id,catalog_verified=False,training_approved=False)
