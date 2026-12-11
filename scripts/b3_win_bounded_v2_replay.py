"""Experimental PCAP replay; channel equivalence and action semantics remain candidates."""
import json
import os
import time
from collections import Counter
from pathlib import Path
from zipfile import ZipFile
import dpkt
from futures_lab.fast_cursor import Cursor
from futures_lab.fast_xml_registry import load_decoders
from futures_lab.umdf_recovery_fragments import RecoveryFragments
from futures_lab.umdf_snapshot_normalize import snapshot_book
from futures_lab.umdf_candidate_replay import replay_book

from scripts.b3_candidate_replay import records

def main():
    root=Path("b3-data")
    with ZipFile(root/"templates.zip") as z: xml=z.read("templates-5.1.19.xml")
    dec=load_decoders(xml,[156,158,159])
    symbols={}
    for _,tid,payload in records(root/"incremental.zip",(bytes([239,90,110,2]),22001),100000):
        if tid==156:
            for e in dec[156](payload)["RelatedSym"]:
                sid,sym=str(e["SecurityID"]),e["Symbol"]
                if sid in symbols and symbols[sid]!=sym: raise ValueError("Conflicting symbol")
                symbols[sid]=sym
    reference=Path("deep-replay")
    old=json.loads((reference/"candidate-replay.json").read_text())
    previous_meta=json.loads((Path("first-replay")/"candidate-replay.json").read_text())
    expected=old["results"]["WINJ25"]
    candidates={}
    rejected=Counter()
    for _,tid,payload in records(root/"snapshot.zip",(bytes([239,90,111,1]),40001),500000):
        if tid!=159: continue
        msg=dec[159](payload,max_sequence_entries=250000)
        sid=msg.get("SecurityID")
        if symbols.get(str(sid))!="WINJ25": continue
        try:
            sid,symbol,boundary,book=snapshot_book(msg,symbols,"20261015")
            if not book.levels("buy") or not book.levels("sell"): continue
            if boundary==expected["boundary"] and str(msg["SendingTime"])==expected["chronology"]["snapshot_sending_time"]:
                candidates[sid]=(symbol,boundary,book,str(msg["SendingTime"]))
                break
        except (ValueError,KeyError,TypeError) as exc:
            rejected[str(exc)]+=1
    # Reconstruct from identical snapshot, warm up all state on the old prefix,
    # export only subsequent observations. This is not a new trading session.
    warmup=expected["counts"]["packets"]
    if old["max_packets_per_contract"]!=2000000 or warmup!=2000000 or old["reference_run"]!=47200363670 or previous_meta["max_packets_per_contract"]!=200000:
        raise ValueError("Unexpected reference prefix")
    for name in ("snapshot.zip","incremental.zip","templates.zip"):
        before=json.loads((reference/(name+".integrity.json")).read_text())
        after=json.loads((root/(name+".integrity.json")).read_text())
        if before["sha256"]!=after["sha256"]: raise ValueError("Source changed")
    max_packets=2250000
    deadline=time.monotonic()+int(os.environ.get('REPLAY_BUDGET_SECONDS','14400'))
    print('REPLAY_TARGET '+str(max_packets),flush=True)
    candidates={sid:entry for sid,entry in candidates.items() if entry[0]=="WINJ25"}
    if len(candidates)!=1: raise ValueError("Expected one WINJ25 snapshot")
    reference_rows=json.loads((reference/"pretrade-candidates.json").read_text())
    first_rows=json.loads((Path("first-replay")/"pretrade-candidates.json").read_text())+json.loads((Path("reference-replay")/"pretrade-candidates.json").read_text())
    previous={r["sequence"] for r in reference_rows+first_rows if r["symbol"]=="WINJ25"}
    prior_ids={r["trade_id"] for r in reference_rows+first_rows if r["symbol"]=="WINJ25"}
    results={}
    feature_rows=[]
    for sid,(symbol,boundary,book,snapshot_time) in candidates.items():
        if boundary!=old["results"][symbol]["boundary"] or snapshot_time!=old["results"][symbol]["chronology"]["snapshot_sending_time"]: raise ValueError("Reference snapshot mismatch")
        chronology={"snapshot_sending_time":snapshot_time,"first_incremental_sending_time":None,"incrementals_before_snapshot_send":0}
        stats=Counter()
        seen=set()
        local_rows=[]
        def packets():
            started=False
            for seq,tid,payload in records(root/"incremental.zip",(bytes([239,90,110,2]),22001),8000000):
                if not started:
                    if seq!=(boundary+1)%2**32: continue
                    started=True
                if tid==122: raise ValueError("Sequence reset")
                message=dec[158](payload) if tid==158 else None
                if message is not None:
                    stamp=str(message.get("SendingTime"))
                    if chronology["first_incremental_sending_time"] is None:
                        chronology["first_incremental_sending_time"]=stamp
                    if stamp<snapshot_time:
                        chronology["incrementals_before_snapshot_send"]+=1
                yield seq,message
        error=None
        try:
            for row in replay_book(book,sid,symbol,boundary,packets(),"20261015"):
                stats["packets"]+=1
                stats["updates"]+=row["updates"]
                stats["trades"]+=row["trades"]
                for trade in row["pretrade"]:
                    if trade["trade_id"] in seen:
                        stats["duplicate_trade_ids"]+=1
                        continue
                    seen.add(trade["trade_id"])
                    if stats["packets"]>warmup:
                        if row["sequence"] in previous: raise ValueError("Overlapping replay observations")
                        local_rows.append(dict(symbol=symbol,sequence=row["sequence"],**trade))
                n=stats["packets"]
                if n%25000==0:
                    print("REPLAY_PROGRESS "+json.dumps(dict(packets=n,rows=len(local_rows),sequence=row["sequence"])),flush=True)
                # Persist only a validated, disjoint segment. A partial report is
                # sufficient for the frozen transfer, not a resumable book state.
                if n>warmup and n%25000==0 and local_rows and prior_ids.issubset(seen) and book.valid:
                    checkpoint=dict(boundary=boundary,chronology=chronology,counts={**stats,"pretrade_rows":len(local_rows)},error=None,book_valid=True,matched=True)
                    meta=dict(max_packets_per_contract=max_packets,warmup_packets=warmup,reference_run=47210881947,first_reference_run=47016558306,overlap_sequence_count=0,independent_session=False,feature_schema="candidate_prior_flow_ofi_superdom_v4",snapshot_chronology_verified=False,results={symbol:checkpoint},rejected=rejected,wire_sequence_verified=False,training_approved=False,live_approved=False,partial_segment=True)
                    for name,obj in (("pretrade-candidates.json",local_rows),("candidate-replay.json",meta)):
                        tmp=root/(name+".tmp")
                        tmp.write_text(json.dumps(obj))
                        tmp.replace(root/name)
                if n>=max_packets: break
                if n%25000==0 and time.monotonic()>=deadline:
                    print("REPLAY_SOFT_BUDGET "+str(n),flush=True)
                    break
        except (ValueError,KeyError,TypeError,RuntimeError) as exc:
            error=str(exc)
        if error is None and book.valid and stats["packets"]>warmup and local_rows and prior_ids.issubset(seen):
            feature_rows.extend(local_rows)
        else:
            raise ValueError(f"Extension unavailable: {error}, packets={stats['packets']}")
        stats['pretrade_rows']=len(local_rows)
        results[symbol]=dict(boundary=boundary,chronology=chronology,counts=stats,error=error,book_valid=book.valid,matched=stats["packets"]>0)
    report=dict(partial_segment=stats['packets']<max_packets,max_packets_per_contract=max_packets,warmup_packets=warmup,reference_run=47210881947,first_reference_run=47016558306,overlap_sequence_count=0,independent_session=False,feature_schema='candidate_prior_flow_ofi_superdom_v4',snapshot_chronology_verified=False,results=results,rejected=rejected,wire_sequence_verified=False,training_approved=False,live_approved=False)
    (root/"candidate-replay.json").write_text(json.dumps(report,indent=2))
    (root/'pretrade-candidates.json').write_text(json.dumps(feature_rows))
    print(json.dumps(report))
if __name__=="__main__": main()
