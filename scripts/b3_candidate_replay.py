"""Experimental PCAP replay; channel equivalence and action semantics remain candidates."""
import json
import os
from collections import Counter
from pathlib import Path
from zipfile import ZipFile
import dpkt
from futures_lab.fast_cursor import Cursor
from futures_lab.fast_xml_registry import load_decoders
from futures_lab.umdf_recovery_fragments import RecoveryFragments
from futures_lab.umdf_snapshot_normalize import snapshot_book
from futures_lab.umdf_candidate_replay import replay_book

def records(path,destination,limit):
    assembler=RecoveryFragments()
    with ZipFile(path) as z:
        members=[i for i in z.infolist() if i.filename.lower().endswith(".pcap")]
        if len(members)!=1: raise ValueError("Expected one PCAP")
        with z.open(members[0]) as f:
            for n,(_,raw) in enumerate(dpkt.pcap.Reader(f),1):
                if n>limit: break
                ip=dpkt.ethernet.Ethernet(raw).data
                if not isinstance(ip,dpkt.ip.IP) or not isinstance(ip.data,dpkt.udp.UDP): continue
                if (ip.dst,ip.data.dport)!=destination: continue
                for seq,payload in assembler.feed(bytes(ip.data.data)):
                    c=Cursor(payload)
                    if not c.pmap()[0]: raise ValueError("Implicit template")
                    yield seq,c.integer(),payload
    if assembler.dropped: raise ValueError("Dropped fragments")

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
    candidates={}
    rejected=Counter()
    for _,tid,payload in records(root/"snapshot.zip",(bytes([239,90,111,1]),40001),500000):
        if tid!=159: continue
        msg=dec[159](payload,max_sequence_entries=250000)
        sid=msg.get("SecurityID")
        if sid in candidates or not symbols.get(str(sid),"").startswith(("WIN","WDO")): continue
        try:
            sid,symbol,boundary,book=snapshot_book(msg,symbols,"20261015")
            if not book.levels("buy") or not book.levels("sell"): continue
            candidates[sid]=(symbol,boundary,book,str(msg["SendingTime"]))
        except (ValueError,KeyError,TypeError) as exc:
            rejected[str(exc)]+=1
    max_packets=int(os.environ.get("B3_REPLAY_PACKETS","200000"))
    if not 50000<=max_packets<=500000: raise ValueError("Invalid replay limit")
    results={}
    feature_rows=[]
    for sid,(symbol,boundary,book,snapshot_time) in candidates.items():
        chronology={"snapshot_sending_time":snapshot_time,"first_incremental_sending_time":None,"incrementals_before_snapshot_send":0}
        stats=Counter()
        seen=set()
        local_rows=[]
        def packets():
            started=False
            for seq,tid,payload in records(root/"incremental.zip",(bytes([239,90,110,2]),22001),max_packets+100000):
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
                    local_rows.append(dict(symbol=symbol,sequence=row["sequence"],**trade))
                if stats["packets"]>=max_packets: break
        except (ValueError,KeyError,TypeError,RuntimeError) as exc:
            error=str(exc)
        if error is None and book.valid:
            feature_rows.extend(local_rows)
        stats['pretrade_rows']=len(local_rows)
        results[symbol]=dict(boundary=boundary,chronology=chronology,counts=stats,error=error,book_valid=book.valid,matched=stats["packets"]>0)
    report=dict(max_packets_per_contract=max_packets,feature_schema='candidate_prior_flow_ofi_superdom_v4',snapshot_chronology_verified=False,results=results,rejected=rejected,wire_sequence_verified=False,training_approved=False,live_approved=False)
    (root/"candidate-replay.json").write_text(json.dumps(report,indent=2))
    (root/'pretrade-candidates.json').write_text(json.dumps(feature_rows))
    print(json.dumps(report))
if __name__=="__main__": main()
