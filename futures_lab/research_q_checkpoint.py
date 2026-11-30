"""Local paper-only Q checkpoints. Digest detects corruption, not authenticity."""
import json
import hashlib
import re
from fractions import Fraction
from pathlib import Path
from .research_q_agent import QAgent

def _canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()

def save_checkpoint(agent, directory, *, symbol, trained_until_ns, state_schema):
    if not isinstance(agent,QAgent) or not re.fullmatch(r"(WIN|WDO)[FGHJKMNQUVXZ][0-9]{2}",symbol):
        raise ValueError("Invalid agent or contract")
    if type(trained_until_ns) is not int or trained_until_ns<0 or not isinstance(state_schema,str) or not state_schema:
        raise ValueError("Invalid provenance")
    payload=dict(version=1,symbol=symbol,trained_until_ns=trained_until_ns,
        state_schema=state_schema,alpha=str(agent.alpha),gamma=str(agent.gamma),
        max_states=agent.max_states,mode="PAPER_ONLY",
        rows=[[list(s),[[a,str(v)] for a,v in sorted(actions.items())]]
              for s,actions in sorted(agent._q.items())])
    raw=_canonical(payload)
    digest=hashlib.sha256(raw).hexdigest()
    directory=Path(directory)
    directory.mkdir(parents=True,exist_ok=True)
    path=directory/(digest+".json")
    with path.open("xb") as f:
        f.write(raw)
    return path

def load_checkpoint(path, *, symbol, state_schema, before_ns):
    path=Path(path)
    with path.open("rb") as f:
        raw=f.read(16000001)
    if len(raw)>16000000 or path.name!=hashlib.sha256(raw).hexdigest()+".json":
        raise ValueError("Checkpoint integrity failure")
    p=json.loads(raw)
    if p["version"]!=1 or p["mode"]!="PAPER_ONLY" or p["symbol"]!=symbol or p["state_schema"]!=state_schema:
        raise ValueError("Incompatible checkpoint")
    if type(before_ns) is not int or type(p["trained_until_ns"]) is not int or not 0<=p["trained_until_ns"]<before_ns:
        raise ValueError("Checkpoint overlaps evaluation")
    if type(p["max_states"]) is not int or not 1<=p["max_states"]<=10000 or len(p["rows"])>p["max_states"]:
        raise ValueError("Invalid capacity")
    agent=QAgent(alpha=Fraction(p["alpha"]),gamma=Fraction(p["gamma"]),max_states=p["max_states"])
    for state,actions in p["rows"]:
        state=tuple(state)
        agent._state(state)
        if state in agent._q or not 1<=len(actions)<=3:
            raise ValueError("Invalid state rows")
        values={}
        for action,value in actions:
            if type(action) is not int or action not in agent.actions or action in values:
                raise ValueError("Invalid action")
            values[action]=Fraction(value)
        agent._q[state]=values
    return agent
