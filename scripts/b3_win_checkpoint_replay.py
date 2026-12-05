"""Bounded replay with durable, hash-checked JSON checkpoints; offline candidate only."""
import hashlib
import json
import os
from collections import Counter
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile
from futures_lab.umdf_replay_checkpoint import replay_book_checkpointed,dump_state,restore_state
from futures_lab.umdf_candidate_replay import replay_book
from futures_lab.umdf_order_book import OrderBook,Order

STAGES=(500000,1000000,1500000,2000000,2250000)
WARMUP=2000000
DATE="20261015"

def self_test():
    def book():
        b=OrderBook()
        b.initialize([Order("bid","buy",100,150),Order("ask","sell",101,200)])
        return b
    packets=[]
    for s in range(1,48):
        entries=[dict(SecurityID=1,MDEntryType="2",MDUpdateAction=0,TradeID=str(s if s!=25 else 24),MDEntryPx=Decimal(505),MDEntrySize=2)]
        if s%3==0:
            entries.append(dict(SecurityID=1,MDEntryType="0",MDUpdateAction=1,OrderID="bid",MDEntryPx=Decimal(500),MDEntrySize=150+s))
        packets.append((s,dict(SendingTime=DATE+f"{s:09d}",MDEntries=entries)))
    reference=list(replay_book(book(),1,"WINJ25",0,packets,DATE))
    b=book();state={}
    first=list(replay_book_checkpointed(b,1,"WINJ25",0,packets[:23],DATE,state))
    saved=json.loads(json.dumps(dump_state(b,state)))
    b,state=restore_state(saved)
    rest=list(replay_book_checkpointed(b,1,"WINJ25",0,packets[23:],DATE,state))
    assert first+rest==reference
    assert state["previous"]==47
    try:
        list(replay_book_checkpointed(b,1,"WINJ25",0,[(49,None)],DATE,state))
    except ValueError: pass
    else: raise AssertionError("Sequence gap accepted")

def main():
    from scripts.b3_candidate_replay import records
    from futures_lab.fast_xml_registry import load_decoders
    from futures_lab.umdf_snapshot_normalize import snapshot_book
    self_test()
    target=int(os.environ["CHECKPOINT_TARGET"])
    if target not in STAGES: raise ValueError("Unexpected stage")
    start=STAGES[STAGES.index(target)-1] if target!=STAGES[0] else 0
    root=Path("b3-data")
    expected=json.loads(Path("deep-replay/candidate-replay.json").read_text())["results"]["WINJ25"]
    boundary=expected["boundary"]
    hashes={name:json.loads((Path("deep-replay")/(name+".integrity.json")).read_text())["sha256"] for name in ("snapshot.zip","incremental.zip","templates.zip")}
    for name in ("incremental.zip","templates.zip")+(("snapshot.zip",) if start==0 else ()):
        if json.loads((root/(name+".integrity.json")).read_text())["sha256"]!=hashes[name]:
            raise ValueError("Source changed")
    with ZipFile(root/"templates.zip") as z: xml=z.read("templates-5.1.19.xml")
    dec=load_decoders(xml,[156,158,159])
    expected_rows={}
    for folder in ("first-replay","reference-replay","deep-replay"):
        for r in json.loads((Path(folder)/"pretrade-candidates.json").read_text()):
            if r["symbol"]!="WINJ25": continue
            key=(r["sequence"],r["trade_id"])
            if key in expected_rows: raise ValueError("Duplicate historical row")
            expected_rows[key]=r
    prior_ids={key[1] for key in expected_rows}
    prior_sequences={key[0] for key in expected_rows}
    if start==0:
        symbols={}
        for _,tid,payload in records(root/"incremental.zip",(bytes([239,90,110,2]),22001),100000):
            if tid==156:
                for e in dec[156](payload)["RelatedSym"]:
                    sid,sym=str(e["SecurityID"]),e["Symbol"]
                    if sid in symbols and symbols[sid]!=sym: raise ValueError("Conflicting symbol")
                    symbols[sid]=sym
        found=None
        for _,tid,payload in records(root/"snapshot.zip",(bytes([239,90,111,1]),40001),500000):
            if tid!=159: continue
            msg=dec[159](payload,max_sequence_entries=250000)
            if symbols.get(str(msg.get("SecurityID")))!="WINJ25": continue
            if msg.get("LastMsgSeqNumProcessed")!=boundary or str(msg["SendingTime"])!=expected["chronology"]["snapshot_sending_time"]: continue
            found=snapshot_book(msg,symbols,DATE)
            break
        if found is None: raise ValueError("Original snapshot missing")
        sid,symbol,_,book=found
        if not book.levels("buy") or not book.levels("sell"): raise ValueError("Empty snapshot side")
        state={};stats=Counter();seen=set();matched=0
        chronology=dict(snapshot_sending_time=expected["chronology"]["snapshot_sending_time"],first_incremental_sending_time=None,incrementals_before_snapshot_send=0)
    else:
        p=Path("previous/checkpoint.json")
        raw=p.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=Path("previous/checkpoint.sha256").read_text().strip():
            raise ValueError("Checkpoint digest mismatch")
        saved=json.loads(raw)
        if saved["source_hashes"]!=hashes or saved["boundary"]!=boundary or saved["packets"]!=start or saved["symbol"]!="WINJ25":
            raise ValueError("Checkpoint source or stage mismatch")
        sid=saved["sid"];symbol=saved["symbol"]
        book,state=restore_state(saved["replay"])
        stats=Counter(saved["stats"]);seen=set(saved["seen"]);matched=saved["matched"];chronology=saved["chronology"]
        if state["previous"]!=boundary+start or stats["packets"]!=start: raise ValueError("Checkpoint sequence mismatch")
    resume=boundary+start
    local_rows=[]
    def packets():
        started=False
        for seq,tid,payload in records(root/"incremental.zip",(bytes([239,90,110,2]),22001),8000000):
            if not started:
                if seq<=resume: continue
                if seq!=resume+1: raise ValueError("Resume gap")
                started=True
            if tid==122: raise ValueError("Sequence reset")
            msg=dec[158](payload) if tid==158 else None
            if msg is not None:
                stamp=str(msg.get("SendingTime"))
                if chronology["first_incremental_sending_time"] is None: chronology["first_incremental_sending_time"]=stamp
                if stamp<chronology["snapshot_sending_time"]: chronology["incrementals_before_snapshot_send"]+=1
            yield seq,msg
    for row in replay_book_checkpointed(book,sid,symbol,boundary,packets(),DATE,state):
        stats["packets"]+=1;stats["updates"]+=row["updates"];stats["trades"]+=row["trades"]
        for trade in row["pretrade"]:
            if trade["trade_id"] in seen:
                stats["duplicate_trade_ids"]+=1
                continue
            seen.add(trade["trade_id"])
            rec=dict(symbol=symbol,sequence=row["sequence"],**trade)
            if stats["packets"]<=WARMUP:
                key=(row["sequence"],trade["trade_id"])
                if expected_rows.get(key)!=rec: raise ValueError("Historical row mismatch "+str(key))
                matched+=1
            else:
                if row["sequence"] in prior_sequences or trade["trade_id"] in prior_ids: raise ValueError("Historical overlap")
                local_rows.append(rec)
        if stats["packets"]%25000==0:
            print("CHECKPOINT_PROGRESS "+json.dumps(dict(packets=stats["packets"],matched=matched,rows=len(local_rows))),flush=True)
        if stats["packets"]==target: break
    if stats["packets"]!=target or not book.valid or state["previous"]!=boundary+target:
        raise ValueError("Incomplete stage")
    if target>=WARMUP and (matched!=len(expected_rows) or not prior_ids.issubset(seen)):
        raise ValueError("Historical reconstruction incomplete")
    output=Path("checkpoint");output.mkdir(exist_ok=True)
    payload=dict(source_hashes=hashes,boundary=boundary,packets=target,sid=sid,symbol=symbol,
                 stats=dict(stats),seen=sorted(seen),matched=matched,chronology=chronology,replay=dump_state(book,state))
    raw=json.dumps(payload,separators=(",",":"),allow_nan=False).encode()
    (output/"checkpoint.json").write_bytes(raw)
    digest=hashlib.sha256(raw).hexdigest()
    (output/"checkpoint.sha256").write_text(digest+"\n")
    print("CHECKPOINT_READY "+json.dumps(dict(packets=target,matched=matched,new_rows=len(local_rows),sequence=state["previous"],sha256=digest)),flush=True)
    if target>WARMUP:
        if not local_rows: raise ValueError("No new observations")
        # Reuse exact reference manifests; snapshot need not be downloaded again.
        for name in hashes:
            (root/(name+".integrity.json")).write_bytes((Path("deep-replay")/(name+".integrity.json")).read_bytes())
        meta=dict(max_packets_per_contract=target,warmup_packets=WARMUP,reference_run=47210881947,
                  first_reference_run=47016558306,overlap_sequence_count=0,independent_session=False,
                  feature_schema="candidate_prior_flow_ofi_superdom_v4",snapshot_chronology_verified=False,
                  wire_sequence_verified=False,training_approved=False,live_approved=False,
                  results={symbol:dict(boundary=boundary,chronology=chronology,counts={**stats,"pretrade_rows":len(local_rows)},error=None,book_valid=True,matched=True)})
        (root/"candidate-replay.json").write_text(json.dumps(meta))
        (root/"pretrade-candidates.json").write_text(json.dumps(local_rows))
        print("CHECKPOINT_REPLAY "+json.dumps(meta),flush=True)

if __name__=="__main__": main()
