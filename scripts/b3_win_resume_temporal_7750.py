"""Resume directly from the verified 5.25M checkpoint; export only new WIN rows."""
import hashlib,json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile
from futures_lab.umdf_replay_temporal import replay_book_checkpointed,dump_state,restore_state
from scripts.b3_win_checkpoint_replay import self_test,DATE
from scripts.b3_candidate_replay import records
from futures_lab.fast_xml_registry import load_decoders

START=7250000
TARGET=7750000
EXPECTED="be8c4f393c530accdba8c0eb994b2d53a079de7647c1d36c9d6d42eb2e121a7e"
def main():
    self_test()
    from scripts.b3_win_temporal_features import self_test as temporal_test, features
    temporal_test()
    root=Path("b3-data")
    raw=Path("previous/checkpoint.json").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=EXPECTED or Path("previous/checkpoint.sha256").read_text().strip()!=EXPECTED:
        raise ValueError("Frozen checkpoint identity mismatch")
    saved=json.loads(raw)
    hashes=saved["source_hashes"]
    for name in ("incremental.zip","templates.zip"):
        if json.loads((root/(name+".integrity.json")).read_text())["sha256"]!=hashes[name]:
            raise ValueError("Source changed")
    if saved["packets"]!=START or saved["boundary"]!=18851 or saved["symbol"]!="WINJ25" or saved["matched"]!=424815:
        raise ValueError("Unexpected checkpoint provenance")
    book,state=restore_state(saved["replay"])
    stats=Counter(saved["stats"]);seen=set(saved["seen"]);sid=saved["sid"];symbol=saved["symbol"]
    boundary=saved["boundary"];chronology=saved["chronology"];resume=boundary+START
    if state["previous"]!=resume or stats["packets"]!=START: raise ValueError("Resume mismatch")
    previous_ids=seen.copy()
    with ZipFile(root/"templates.zip") as z: dec=load_decoders(z.read("templates-5.1.19.xml"),[158])
    def packets():
        started=False
        for seq,tid,payload in records(root/"incremental.zip",(bytes([239,90,110,2]),22001),8000000):
            if not started:
                if seq<=resume: continue
                if seq!=resume+1: raise ValueError("Resume gap")
                started=True
            if tid==122: raise ValueError("Sequence reset")
            yield seq,dec[158](payload) if tid==158 else None
    rows=[]
    for row in replay_book_checkpointed(book,sid,symbol,boundary,packets(),DATE,state):
        stats["packets"]+=1;stats["updates"]+=row["updates"];stats["trades"]+=row["trades"]
        for trade in row["pretrade"]:
            if trade["trade_id"] in seen:
                stats["duplicate_trade_ids"]+=1
                continue
            seen.add(trade["trade_id"])
            if row["sequence"]<=resume: raise ValueError("Sequence overlap")
            rows.append(dict(symbol=symbol,sequence=row["sequence"],**trade))
        if stats["packets"]%25000==0:
            print("EXTEND_PROGRESS "+json.dumps(dict(packets=stats["packets"],rows=len(rows))),flush=True)
        if stats["packets"]==TARGET: break
    if stats["packets"]!=TARGET or not book.valid or state["previous"]!=boundary+TARGET or not rows:
        raise ValueError("Incomplete extension")
    if previous_ids.intersection(r["trade_id"] for r in rows): raise ValueError("Historical trade overlap")
    vectors=features(rows)
    if len(vectors)!=len(rows) or any(len(v)!=25 for v in vectors): raise ValueError("Temporal alignment mismatch")
    (root/"temporal-features.json").write_text(json.dumps([dict(sequence=r["sequence"],trade_id=r["trade_id"],features=[str(x) for x in v]) for r,v in zip(rows,vectors)]))
    out=Path("checkpoint");out.mkdir(exist_ok=True)
    raw=json.dumps(dict(source_hashes=hashes,boundary=boundary,packets=TARGET,sid=sid,symbol=symbol,
        stats=dict(stats),seen=sorted(seen),matched=saved["matched"],chronology=chronology,replay=dump_state(book,state)),
        separators=(",",":"),allow_nan=False).encode()
    digest=hashlib.sha256(raw).hexdigest()
    (out/"checkpoint.json").write_bytes(raw);(out/"checkpoint.sha256").write_text(digest+"\n")
    manifest=Path("prior-replay/snapshot.zip.integrity.json").read_bytes()
    if json.loads(manifest)["sha256"]!=hashes["snapshot.zip"]: raise ValueError("Snapshot manifest mismatch")
    (root/"snapshot.zip.integrity.json").write_bytes(manifest)
    meta=dict(reference_run=48376172520,warmup_packets=START,max_packets_per_contract=TARGET,
        overlap_sequence_count=0,independent_session=False,training_approved=False,live_approved=False,
        snapshot_chronology_verified=False,wire_sequence_verified=False,
        results={symbol:dict(boundary=boundary,chronology=chronology,counts={**stats,"pretrade_rows":len(rows)},book_valid=True,error=None,matched=True)})
    (root/"candidate-replay.json").write_text(json.dumps(meta))
    (root/"pretrade-candidates.json").write_text(json.dumps(rows))
    print("EXTEND_READY "+json.dumps(dict(packets=TARGET,new_rows=len(rows),checkpoint_sha256=digest,sequence=state["previous"])),flush=True)
if __name__=="__main__": main()
