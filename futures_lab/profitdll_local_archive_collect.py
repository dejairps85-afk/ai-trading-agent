"""Authorized local archival collection, one contract/day per worker.

The worker writes only to a private staging directory. The parent validates
the complete archive after clean worker exit and publishes it without
overwriting an existing file. No order routing or model updates.
"""
import argparse,getpass,json,os,re,sys,tempfile
from datetime import datetime,time
from pathlib import Path
from zoneinfo import ZoneInfo
from .profitdll_local_probe import supervised
from .profitdll_history_archive import save_request,read_into,LIMIT
from .profitdll_history_consumer import HistoricalRequest
from .profitdll_history_transport import HistoryTransport
from .profitdll_windows_history import WindowsHistoryBackend
from .ingestion_rules import file_sha256

def _native_archive(stage,path,sha,symbol,day,activation,user,password,max_events,connect_timeout,history_timeout):
    request=HistoricalRequest(symbol,day,max_events=max_events)
    transport=HistoryTransport(WindowsHistoryBackend(path,expected_sha256=sha,abi_reviewed=True))
    r=transport.collect(request,activation=activation,user=user,password=password,connect_timeout=connect_timeout,history_timeout=history_timeout)
    if not r["structurally_valid"]:
        return dict(structurally_valid=False,failure="history_rejected_or_incomplete")
    m=save_request(request,stage,dll_sha256=sha)
    return dict(structurally_valid=True,records=m["records"],archive_digest=m["archive_digest"])

def collect_archive(destination,*,symbol,day,sha,max_events,worker,args,timeout):
    # Validate contract/date before allocating any file or starting a worker.
    req=HistoricalRequest(symbol,day,max_events=max_events)
    if max_events>LIMIT or not re.fullmatch(r"[0-9a-f]{64}",sha):raise ValueError("Invalid archive limit or DLL digest")
    destination=Path(destination)
    if destination.suffix.lower()!=".sqlite":raise ValueError("Expected .sqlite destination")
    parent=destination.parent.resolve(strict=True)
    destination=parent/destination.name
    if os.path.lexists(destination):raise FileExistsError("Archive destination exists")
    with tempfile.TemporaryDirectory(prefix=".quantumflow-staging-",dir=parent) as tmp:
        stage=Path(tmp)/"history.sqlite"
        r=supervised(worker,(str(stage),*args),timeout=timeout)
        if not r["structurally_valid"]:
            return dict(structurally_valid=False,failure=r.get("failure","worker_rejected"),archive_saved=False,order_permission=False,training_approved=False,live_approved=False)
        if not stage.is_file() or stage.is_symlink():raise ValueError("Missing staged archive")
        seen=set();last=None
        zone=ZoneInfo("America/Sao_Paulo")
        def validate(e):
            nonlocal last
            if e.symbol!=symbol or type(e.trade_id) is not str or not e.trade_id.isdigit() or int(e.trade_id)>4294967295 or str(int(e.trade_id))!=e.trade_id or e.trade_id in seen:raise ValueError("Invalid archived identity")
            if e.stamp.utcoffset() is None:raise ValueError("Missing timezone")
            stamp=e.stamp.astimezone(zone)
            if stamp.date()!=req.day or not time(9,15)<=stamp.time()<=time(16,30) or (last is not None and stamp<last):raise ValueError("Invalid archived chronology")
            if type(e.price_ticks) is not int or e.price_ticks<=0 or type(e.quantity) is not int or e.quantity<=0:raise ValueError("Invalid archived value")
            seen.add(e.trade_id);last=stamp
        m=read_into(stage,symbol=symbol,session_date=day,consumer=validate,max_events=max_events)
        if m["dll_sha256"]!=sha or m["archive_digest"]!=r.get("archive_digest") or m["records"]!=r.get("records"):raise ValueError("Worker archive manifest mismatch")
        # Same-volume hard link: no overwrite even if destination appears
        # during collection. Unsupported filesystems fail closed.
        os.link(stage,destination)
        return dict(structurally_valid=True,archive_saved=True,records=m["records"],symbol=symbol,session_date=day,archive_digest=m["archive_digest"],trade_type_counts=m["trade_type_counts"],source_provenance_verified=False,source_completeness_verified=False,side_source_verified=False,source_license_verified=False,order_permission=False,training_approved=False,live_approved=False)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dll",type=Path,required=True)
    p.add_argument("--sha256",required=True)
    p.add_argument("--abi-reviewed",action="store_true")
    p.add_argument("--local-storage-authorized",action="store_true")
    p.add_argument("--symbol",required=True)
    p.add_argument("--session-date",required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--max-events",type=int,default=LIMIT)
    p.add_argument("--connect-timeout",type=int,default=30)
    p.add_argument("--history-timeout",type=int,default=300)
    p.add_argument("--worker-timeout",type=int,default=600)
    a=p.parse_args(argv)
    try:
        if sys.platform!="win32" or not a.abi_reviewed or not a.local_storage_authorized:raise ValueError("Authorized Windows SDK and local storage review required")
        r=HistoricalRequest(a.symbol,a.session_date,max_events=a.max_events)
        if r.day>=datetime.now(ZoneInfo("America/Sao_Paulo")).date():raise ValueError("Completed past session required")
        if not re.fullmatch(r"[0-9a-f]{64}",a.sha256) or a.dll.name.lower()!="profitdll.dll" or file_sha256(a.dll)!=a.sha256:raise ValueError("DLL identity mismatch")
        if not (0<a.max_events<=LIMIT and 0<a.connect_timeout<=3600 and 0<a.history_timeout<=3600 and a.connect_timeout+a.history_timeout<a.worker_timeout<=7200):raise ValueError("Invalid collection limits")
        if a.output.suffix.lower()!=".sqlite" or not a.output.parent.is_dir() or os.path.lexists(a.output):raise ValueError("New local SQLite path required")
        if not sys.stdin.isatty():raise ValueError("Interactive terminal required")
    except (OSError,ValueError,TypeError):p.exit(2,"Collection configuration rejected; review local prerequisites.\n")
    activation=getpass.getpass("Activation key: ")
    user=getpass.getpass("User: ")
    password=getpass.getpass("Password: ")
    try:
        result=collect_archive(a.output,symbol=a.symbol,day=a.session_date,sha=a.sha256,max_events=a.max_events,worker=_native_archive,args=(str(a.dll.resolve()),a.sha256,a.symbol,a.session_date,activation,user,password,a.max_events,a.connect_timeout,a.history_timeout),timeout=a.worker_timeout)
    except Exception:
        result=dict(structurally_valid=False,archive_saved=False,failure="local_archive_rejected",order_permission=False,training_approved=False,live_approved=False)
    finally:
        del activation,user,password
    print(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))
    return 0 if result["archive_saved"] else 2

if __name__=="__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    raise SystemExit(main())
