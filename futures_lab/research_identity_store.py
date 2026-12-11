"""Isolate shadow history by declared research identity."""
import hashlib
import json
import re
from .research_identity import research_identity


class IdentityStore:
    def __init__(self, store, *, identities):
        self.store=store
        self.identities=dict(identities)
        if not self.identities or any(not isinstance(k,str) or not k or
                not isinstance(v,str) or not re.fullmatch(r"[0-9a-f]{64}",v)
                for k,v in self.identities.items()):
            raise ValueError("Invalid research identities")

    @classmethod
    def from_metadata(cls, store, *, metadata):
        return cls(store,identities={k:research_identity(**v)
                                    for k,v in metadata.items()})

    def record(self, *, id, symbol, model, decision_ns, direction, features):
        identity=self.identities.get(model)
        if identity is None:
            raise ValueError("Unregistered model")
        key=hashlib.sha256(json.dumps([identity,id],separators=(",",":")).encode()).hexdigest()
        self.store.record(id=key,symbol=symbol,model=model,
            decision_ns=decision_ns,direction=direction,
            features=dict(features,research_identity=identity))
        return key

    def resolved_before(self, cutoff_ns):
        return tuple(row for row in self.store.resolved_before(cutoff_ns)
                     if row["model"] in self.identities and
                     row["features"].get("research_identity")==self.identities[row["model"]])
