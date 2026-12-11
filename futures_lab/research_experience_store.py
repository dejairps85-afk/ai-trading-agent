"""Local research memory. No live execution or automatic training."""
import sqlite3
import json
import re
from decimal import Decimal

class ExperienceStore:
    def __init__(self,path):
        self.db=sqlite3.connect(path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS decisions(
          id TEXT PRIMARY KEY, symbol TEXT NOT NULL, model TEXT NOT NULL,
          decision_ns INTEGER NOT NULL, features TEXT NOT NULL, direction INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS outcomes(
          id TEXT PRIMARY KEY REFERENCES decisions(id), observed_ns INTEGER NOT NULL,
          net TEXT NOT NULL);
        """)
    def close(self):
        self.db.close()
    def record(self, *, id, symbol, model, decision_ns, features, direction):
        if not all(isinstance(v,str) and v.strip() for v in (id,model)):
            raise ValueError("Missing identity")
        if not isinstance(symbol,str) or not re.fullmatch(r"(WIN|WDO)[FGHJKMNQUVXZ][0-9]{2}",symbol):
            raise ValueError("Explicit contract required")
        if type(decision_ns) is not int or decision_ns<0 or type(direction) is not int or direction not in (-1,0,1):
            raise ValueError("Invalid decision")
        if not isinstance(features,dict):
            raise ValueError("Expected feature mapping")
        payload=json.dumps(features,sort_keys=True,allow_nan=False)
        with self.db:
            self.db.execute("INSERT INTO decisions VALUES(?,?,?,?,?,?)",(id,symbol,model,decision_ns,payload,direction))
    def resolve(self, *, id, observed_ns, net):
        if type(observed_ns) is not int or not isinstance(net,Decimal) or not net.is_finite():
            raise ValueError("Invalid outcome")
        with self.db:
            row=self.db.execute("SELECT decision_ns FROM decisions WHERE id=?",(id,)).fetchone()
            if row is None or observed_ns<=row[0]:
                raise ValueError("Outcome must follow known decision")
            self.db.execute("INSERT INTO outcomes VALUES(?,?,?)",(id,observed_ns,str(net)))
    def resolved_before(self, cutoff_ns):
        if type(cutoff_ns) is not int or cutoff_ns<0:
            raise ValueError("Invalid cutoff")
        rows=self.db.execute("""SELECT d.id,d.symbol,d.model,d.decision_ns,d.features,d.direction,o.observed_ns,o.net
          FROM decisions d JOIN outcomes o ON d.id=o.id WHERE o.observed_ns<?
          ORDER BY d.decision_ns,d.id""",(cutoff_ns,))
        return tuple(dict(id=i,symbol=s,model=m,decision_ns=t,features=json.loads(f),direction=a,
            observed_ns=u,net=Decimal(n),mode="PAPER_ONLY") for i,s,m,t,f,a,u,n in rows)
