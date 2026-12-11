"""Local archive of completed normalized historical requests.

No source authenticity, license, completeness or executable PnL is implied.
No credentials, participant identifiers or native library contents stored.
SHA-256 detects accidental changes; it is not a signature.
"""
import hashlib,json,os,sqlite3
from datetime import datetime
from pathlib import Path
from .profitdll_history_consumer import HistoricalRequest,TRADE_TYPES
from .session_observer import TradeEvent
from .paired_aggression_study import PairedAggressionStudy
from .paired_aggression_csv import FROZEN_HOLDOUT

VERSION=1
LIMIT=6000000

def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")

def record(e):
    return [e.symbol,e.trade_id,e.stamp.isoformat(),e.price_ticks,e.quantity,e.side]

def digest_add(h,value):
    h.update(canonical(value)+b"\n")

def save_request(request,path,*,dll_sha256):
    if type(request) is not HistoricalRequest or not request.report()["structurally_valid"]:raise ValueError("Completed nonempty request required")
    import re
    if not isinstance(dll_sha256,str) or not re.fullmatch(r"[0-9a-f]{64}",dll_sha256):raise ValueError("Explicit DLL digest required")
    if request.day.isoformat() in FROZEN_HOLDOUT:raise ValueError("Frozen holdout")
    if len(request.events)>LIMIT:raise ValueError("Archive capacity exceeded")
    path=Path(path)
    # Exclusive creation: never overwrite an existing source or report.
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    os.close(fd)
    db=None
    try:
        db=sqlite3.connect(path)
        db.execute("CREATE TABLE manifest (payload TEXT NOT NULL, digest TEXT NOT NULL)")
        db.execute("CREATE TABLE events (seq INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
        manifest=dict(version=VERSION,symbol=request.symbol,session_date=request.day.isoformat(),records=len(request.events),dll_sha256=dll_sha256,trade_type_counts={str(k):v for k,v in request.types.items()},source_kind="normalized_historical_callback_archive",source_provenance_verified=False,source_completeness_verified=False,source_license_verified=False,side_source_verified=False,order_permission=False,live_approved=False,training_approved=False)
        h=hashlib.sha256();digest_add(h,manifest)
        def rows():
            for i,e in enumerate(request.events):
                data=record(e);digest_add(h,data)
                yield i,canonical(data).decode("utf-8")
        db.executemany("INSERT INTO events VALUES (?,?)",rows())
        db.execute("INSERT INTO manifest VALUES (?,?)",(canonical(manifest).decode("utf-8"),h.hexdigest()))
        db.commit()
        db.close();db=None
        return dict(manifest,archive_digest=h.hexdigest())
    except BaseException:
        if db is not None:db.close()
        path.unlink(missing_ok=True)
        raise

def read_into(path,*,symbol,session_date,consumer,max_events=LIMIT):
    """Validate every row and digest before a caller accepts any report.
    Consumer must be disposable: a corrupt archive may fail after callbacks.
    """
    if session_date in FROZEN_HOLDOUT:raise ValueError("Frozen holdout")
    if type(max_events) is not int or not 1<=max_events<=LIMIT:raise ValueError("Invalid capacity")
    path=Path(path).resolve(strict=True)
    db=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
    try:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        manifests=db.execute("SELECT payload,digest FROM manifest LIMIT 2").fetchall()
        if len(manifests)!=1:raise ValueError("Invalid manifest count")
        m=json.loads(manifests[0][0]);expected=manifests[0][1]
        fields={"version","symbol","session_date","records","dll_sha256","trade_type_counts","source_kind","source_provenance_verified","source_completeness_verified","source_license_verified","side_source_verified","order_permission","live_approved","training_approved"}
        if not isinstance(m,dict) or set(m)!=fields or m["version"]!=VERSION or m["symbol"]!=symbol or m["session_date"]!=session_date or m["source_kind"]!="normalized_historical_callback_archive":raise ValueError("Manifest mismatch")
        import re
        if not isinstance(m["dll_sha256"],str) or not re.fullmatch(r"[0-9a-f]{64}",m["dll_sha256"]):raise ValueError("Invalid DLL digest")
        for k in ("source_provenance_verified","source_completeness_verified","source_license_verified","side_source_verified","order_permission","live_approved","training_approved"):
            if m[k] is not False:raise ValueError("Unapproved manifest claim")
        n=m["records"];types=m["trade_type_counts"]
        if type(n) is not int or not 0<n<=max_events or not isinstance(types,dict) or any(k not in {str(t) for t in TRADE_TYPES} or type(v) is not int or v<=0 for k,v in types.items()) or sum(types.values())!=n:raise ValueError("Invalid archive counts")
        h=hashlib.sha256();digest_add(h,m)
        count=0;side_counts={"buy":0,"sell":0,"unknown":0}
        for seq,payload in db.execute("SELECT seq,payload FROM events ORDER BY seq"):
            if count>=n or seq!=count:raise ValueError("Invalid event sequence")
            v=json.loads(payload)
            if not isinstance(v,list) or len(v)!=6 or v[0]!=symbol or not isinstance(v[2],str) or v[5] not in side_counts:raise ValueError("Invalid archive event")
            e=TradeEvent(v[0],v[1],datetime.fromisoformat(v[2]),v[3],v[4],v[5])
            consumer(e)
            side_counts[e.side]+=1
            digest_add(h,v);count+=1
        expected_sides={"buy":0,"sell":0,"unknown":0}
        for k,v in types.items():expected_sides[TRADE_TYPES[int(k)]]+=v
        if count!=n or h.hexdigest()!=expected or side_counts!=expected_sides:raise ValueError("Archive digest or count mismatch")
        return dict(m,archive_digest=expected)
    finally:db.close()

def study_archives(full_path,mini_path,*,full_symbol,mini_symbol,session_date,max_events=LIMIT):
    if session_date in FROZEN_HOLDOUT:raise ValueError("Frozen holdout")
    if Path(full_path).samefile(mini_path):raise ValueError("Distinct archives required")
    study=PairedAggressionStudy(full_symbol=full_symbol,mini_symbol=mini_symbol,session_date=session_date,max_events=max_events)
    a=read_into(full_path,symbol=full_symbol,session_date=session_date,consumer=study.add,max_events=max_events)
    b=read_into(mini_path,symbol=mini_symbol,session_date=session_date,consumer=study.add,max_events=max_events)
    return dict(study.finish(),archives=[a,b],source_kind="local_normalized_archive_replay",independent_sessions_verified=False)
