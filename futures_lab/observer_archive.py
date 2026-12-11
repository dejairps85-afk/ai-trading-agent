"""Local append-only observer report archive.

Descriptive records only. Integrity hashes detect accidental corruption;
they are not signatures or evidence of source provenance. SQLite transactions
prevent partial commits. No automatic model promotion or network access.
"""
import sqlite3
import json
from hashlib import sha256
from datetime import date
import re

def _canonical(report):
    return json.dumps(report,sort_keys=True,separators=(",",":"),allow_nan=False,ensure_ascii=False)

def _validate(report):
    if not isinstance(report,dict) or report.get("mode")!="OBSERVE_ONLY":
        raise ValueError("Expected observation-only report")
    for key in ("order_permission","training_approved","live_approved","source_completeness_verified","source_provenance_verified","independent_sessions_verified"):
        if report.get(key) is not False:raise ValueError("Unverified or unauthorized report")
    if not re.fullmatch(r"(WIN|WDO)[FGHJKMNQUVXZ][0-9]{2}",report.get("symbol","")):
        raise ValueError("Explicit contract required")
    day=report["session_date"]
    if date.fromisoformat(day).isoformat()!=day:raise ValueError("Invalid date")
    n=report.get("processed_trades")
    if type(n) is not int or n<0:raise ValueError("Invalid trade count")
    valid=report.get("structurally_valid")
    if type(valid) is not bool:raise ValueError("Missing structural status")
    study=report.get("study")
    if valid:
        if n<=0 or report.get("failure") is not None or not isinstance(study,dict):raise ValueError("Invalid successful report")
        if study.get("data_kind")!="trade_ticks":raise ValueError("Incorrect data kind")
        for key in ("book_verified","executable_pnl","independent_sessions_verified","training_approved","live_approved"):
            if study.get(key) is not False:raise ValueError("Unverified study")
        for key in ("observation_ms","latency_ms","horizon_ms","flow_min"):
            if type(study.get(key)) is not int or study[key]<=0:raise ValueError("Invalid study settings")
        completed=study.get("completed_windows")
        if type(completed) is not int or completed<0 or completed>n:raise ValueError("Invalid observation count")
        seen=set()
        total=0
        for p in study["patterns"]:
            key=(p["pattern"],p["flow"])
            if key in seen or key[0] not in ("weak_flow","followed_flow","opposed_flow","stalled_flow") or type(key[1]) is not int or key[1] not in (-1,0,1) or (key[0]=="weak_flow")!=(key[1]==0):raise ValueError("Invalid pattern")
            seen.add(key)
            counts=p["counts"]
            if set(counts)!={"up","down","flat"} or any(type(v) is not int or v<0 for v in counts.values()):raise ValueError("Invalid counts")
            size=p["n"]
            if type(size) is not int or size<=0 or sum(counts.values())!=size:raise ValueError("Pattern count mismatch")
            if set(p["frequencies"])!=set(counts) or any(p["frequencies"][k]!=counts[k]/size for k in counts):raise ValueError("Pattern frequency mismatch")
            total+=size
        if total!=completed:raise ValueError("Window count mismatch")
    elif study is not None or not report.get("failure"):
        raise ValueError("Invalid failed report")
    return day

class ObserverArchive:
    def __init__(self,path):
        self.db=sqlite3.connect(path)
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS observer_reports (
                digest TEXT PRIMARY KEY, symbol TEXT NOT NULL, session_date TEXT NOT NULL,
                payload TEXT NOT NULL)""")

    def append(self,report):
        day=_validate(report)
        payload=_canonical(report)
        digest=sha256(payload.encode("utf-8")).hexdigest()
        with self.db:
            cursor=self.db.execute("INSERT OR IGNORE INTO observer_reports VALUES (?,?,?,?)",
                                   (digest,report["symbol"],day,payload))
            row=self.db.execute("SELECT symbol,session_date,payload FROM observer_reports WHERE digest=?",(digest,)).fetchone()
            if row!=(report["symbol"],day,payload):raise ValueError("Archive integrity mismatch")
        return dict(digest=digest,inserted=cursor.rowcount==1,order_permission=False,training_approved=False)

    def reports(self):
        for digest,symbol,day,payload in self.db.execute("SELECT digest,symbol,session_date,payload FROM observer_reports ORDER BY session_date,symbol,digest"):
            if sha256(payload.encode("utf-8")).hexdigest()!=digest:raise ValueError("Report integrity mismatch")
            report=json.loads(payload)
            if _validate(report)!=day or report["symbol"]!=symbol or _canonical(report)!=payload:raise ValueError("Report metadata mismatch")
            yield report

    def inventory(self):
        reports=list(self.reports())
        valid=[r for r in reports if r["structurally_valid"]]
        return dict(archived_reports=len(reports),valid_reports=len(valid),failed_reports=len(reports)-len(valid),
                    distinct_contract_dates=len({(r["symbol"],r["session_date"]) for r in valid}),
                    independent_sessions_confirmed=0,counts_not_pooled=True,order_permission=False,
                    training_approved=False,live_approved=False,mode="OBSERVE_ONLY")

    def close(self):
        self.db.close()
