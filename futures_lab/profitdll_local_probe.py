"""Isolated one-contract ProfitDLL Market Data probe. No raw trade export.

Run locally on authorized Windows x64 with reviewed SDK and pinned DLL.
Credentials are prompted without echo and passed only to the child process.
No order APIs, automatic login retries, or model updates.
"""
import argparse
import getpass
import json
import multiprocessing as mp
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from .profitdll_history_consumer import HistoricalRequest
from .profitdll_history_transport import HistoryTransport
from .profitdll_windows_history import WindowsHistoryBackend
from .ingestion_rules import file_sha256

MAX_REPORT=4096

def _child(conn,target,args):
    try:
        result=target(*args)
        data=json.dumps(result,allow_nan=False,separators=(",",":")).encode("utf-8")
        if len(data)>MAX_REPORT:raise ValueError("Oversized report")
        conn.send_bytes(data)
    except BaseException:
        # Never expose exception text, paths, credentials or vendor diagnostics.
        conn.send_bytes(b'{"structurally_valid":false,"failure":"worker_failed"}')
    finally:
        conn.close()

def supervised(target,args,*,timeout):
    if type(timeout) not in (int,float) or not 0<timeout<=7200:raise ValueError("Invalid supervisor timeout")
    ctx=mp.get_context("spawn")
    receive,send=ctx.Pipe(duplex=False)
    child=ctx.Process(target=_child,args=(send,target,args))
    started=False
    def failed(reason):
        return dict(structurally_valid=False,failure=reason,order_permission=False,training_approved=False,live_approved=False)
    try:
        child.start();started=True;send.close()
        # Reports are deliberately small. Wait for the entire worker to exit,
        # including native finalization, before accepting any result.
        child.join(timeout)
        if child.is_alive():return failed("worker_timeout")
        if child.exitcode!=0:return failed("worker_exit_failure")
        if not receive.poll():return failed("worker_missing_report")
        try:
            r=json.loads(receive.recv_bytes(MAX_REPORT))
        except (EOFError,OSError,ValueError):return failed("worker_invalid_report")
        if not isinstance(r,dict) or type(r.get("structurally_valid")) is not bool:return failed("worker_invalid_report")
        return dict(r,order_permission=False,training_approved=False,live_approved=False)
    finally:
        receive.close();send.close()
        if started:
            if child.is_alive():
                child.terminate();child.join(3)
                if child.is_alive():child.kill();child.join(3)
            if not child.is_alive():child.close()

def _native_probe(path,sha,symbol,day,activation,user,password,max_events,connect_timeout,history_timeout):
    request=HistoricalRequest(symbol,day,max_events=max_events)
    backend=WindowsHistoryBackend(path,expected_sha256=sha,abi_reviewed=True)
    transport=HistoryTransport(backend)
    raw=transport.collect(request,activation=activation,user=user,password=password,connect_timeout=connect_timeout,history_timeout=history_timeout)
    # Expose only aggregate counts and non-sensitive state, not raw trades,
    # credentials, participant IDs, exceptions or proprietary library contents.
    valid=raw["structurally_valid"]
    return dict(symbol=symbol,session_date=day,dll_sha256=sha,
                structurally_valid=valid,progress=raw["progress"],
                records=raw["records"],trade_type_counts=raw["trade_type_counts"],
                failure=None if valid else "history_rejected_or_incomplete",
                native_request_completed=valid,source_completeness_verified=False,
                side_source_verified=False,source_license_verified=False,
                executable_pnl=False,raw_exported=False,
                order_permission=False,training_approved=False,live_approved=False)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dll",type=Path,required=True)
    p.add_argument("--sha256",required=True)
    p.add_argument("--abi-reviewed",action="store_true")
    p.add_argument("--symbol",required=True)
    p.add_argument("--session-date",required=True)
    p.add_argument("--max-events",type=int,default=6000000)
    p.add_argument("--connect-timeout",type=int,default=30)
    p.add_argument("--history-timeout",type=int,default=300)
    p.add_argument("--worker-timeout",type=int,default=420)
    args=p.parse_args(argv)
    try:
        if sys.platform!="win32":raise ValueError("Run locally on Windows x64")
        if not args.abi_reviewed:raise ValueError("Review local vendor SDK before native loading")
        req=HistoricalRequest(args.symbol,args.session_date,max_events=args.max_events)
        if req.day>=datetime.now(ZoneInfo("America/Sao_Paulo")).date():raise ValueError("Completed past session required")
        if not re.fullmatch(r"[0-9a-f]{64}",args.sha256) or args.dll.name.lower()!="profitdll.dll" or file_sha256(args.dll)!=args.sha256:raise ValueError("DLL identity mismatch")
        if not (0<args.connect_timeout<=3600 and 0<args.history_timeout<=3600 and args.connect_timeout+args.history_timeout<args.worker_timeout<=7200):raise ValueError("Invalid timeout budget")
    except (ValueError,OSError,TypeError) as e:p.exit(2,"Probe configuration rejected: "+str(e)+"\n")
    if not sys.stdin.isatty():p.exit(2,"Interactive local terminal required\n")
    activation=getpass.getpass("Activation key: ")
    user=getpass.getpass("User: ")
    password=getpass.getpass("Password: ")
    try:
        result=supervised(_native_probe,(str(args.dll.resolve()),args.sha256,args.symbol,args.session_date,activation,user,password,args.max_events,args.connect_timeout,args.history_timeout),timeout=args.worker_timeout)
    finally:
        del activation,user,password
    print(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))
    return 0 if result["structurally_valid"] else 2

if __name__=="__main__":
    mp.freeze_support()
    raise SystemExit(main())
