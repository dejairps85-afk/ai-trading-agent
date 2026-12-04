"""Audit user-provided pregão ZIPs, extract only daily WDO/WIN reports, never invent ticks."""
import hashlib
import io
import json
import os
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from zipfile import ZipFile
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import AuthorizedSession

FOLDER="1hZtQZbTYN_icYhim_Q0JPyY86iSy546d"
CONTRACT=re.compile(r"^(WIN|WDO)[FGHJKMNQUVXZ][0-9]{2}$")
FEE_CENTS={"WIN":100,"WDO":240}
TICK_CENTS={"WIN":100,"WDO":500}

def pnl_cents(asset,delta_ticks,contracts=1):
    if type(delta_ticks) is not int or type(contracts) is not int or contracts<1: raise ValueError("Invalid trade")
    return (delta_ticks*TICK_CENTS[asset]-FEE_CENTS[asset])*contracts

def local(tag): return tag.rsplit("}",1)[-1]

def reports(z,member):
    if member.file_size>500_000_000: raise ValueError("XML exceeds audit limit")
    with z.open(member) as f:
        prefix=f.read(8192)
    if b"<!DOCTYPE" in prefix.upper() or b"<!ENTITY" in prefix.upper(): raise ValueError("Unsafe XML")
    if b"bvmf.100.02" in prefix and b"<Instrm>" in prefix: return "instrument_reference",[]
    if b"BVMF.217.01" not in prefix or b"<PricRpt>" not in prefix: return "unknown_xml",[]
    out=[]
    with z.open(member) as f:
        for event,node in ET.iterparse(f,events=("end",)):
            tag=local(node.tag)
            if tag=="PricRpt":
                fields={local(e.tag):e.text for e in node.iter() if len(e)==0}
                symbol=fields.get("TckrSymb","")
                if CONTRACT.fullmatch(symbol):
                    keep=("Dt","TckrSymb","FrstPric","MinPric","MaxPric","TradAvrgPric","LastPric",
                          "RglrTxsQty","AdjstdQt","PrvsAdjstdQt","OpnIntrst","TradQty","FinInstrmQty")
                    out.append({k:fields[k] for k in keep if k in fields})
                node.clear()
            elif tag=="BizGrp": node.clear()
    return "daily_price_report",out

def audit(raw,name):
    rows=[]
    members=[]
    with ZipFile(io.BytesIO(raw)) as outer:
        for info in outer.infolist():
            if info.is_dir(): continue
            if info.file_size>50_000_000: raise ValueError("Nested archive too large")
            if not info.filename.lower().endswith(".zip"):
                members.append(dict(name=info.filename,kind="unknown_member"));continue
            with ZipFile(io.BytesIO(outer.read(info))) as inner:
                for item in inner.infolist():
                    if item.is_dir(): continue
                    kind,records=reports(inner,item) if item.filename.lower().endswith(".xml") else ("unknown_member",[])
                    members.append(dict(name=info.filename+"/"+item.filename,kind=kind,bytes=item.file_size,
                                        wdo_rows=sum(r["TckrSymb"].startswith("WDO") for r in records),
                                        win_rows=sum(r["TckrSymb"].startswith("WIN") for r in records)))
                    rows.extend(dict(source=name,member=info.filename+"/"+item.filename,**r) for r in records)
    return members,rows

def main():
    assert pnl_cents("WDO",1)==260 and pnl_cents("WDO",-1)==-740
    assert pnl_cents("WIN",1)==0 and pnl_cents("WDO",2,3)==2280
    session=AuthorizedSession(Credentials(token=os.environ["DRIVE_ACCESS_TOKEN"]))
    items=[]
    token=None
    while True:
        params=dict(q=f"'{FOLDER}' in parents and trashed = false",fields="nextPageToken,files(id,name,size,md5Checksum)",pageSize=100)
        if token: params["pageToken"]=token
        resp=session.get("https://www.googleapis.com/drive/v3/files",params=params,timeout=60)
        resp.raise_for_status()
        page=resp.json()
        items.extend(f for f in page["files"] if re.fullmatch(r"pesquisa[ _-]*preg(?:ão|ao)?[ _-]*[0-9]*\.zip",f["name"],re.I))
        token=page.get("nextPageToken")
        if not token: break
    if not items: raise ValueError("No source archives")
    results=[]
    rows=[]
    for f in sorted(items,key=lambda x:x["name"]):
        entry=dict(name=f["name"],bytes=int(f["size"]),id=f["id"])
        try:
            if entry["bytes"]>50_000_000: raise ValueError("Archive exceeds bounded audit")
            response=session.get("https://www.googleapis.com/drive/v3/files/"+f["id"],params={"alt":"media"},timeout=120)
            response.raise_for_status()
            raw=response.content
            if len(raw)!=entry["bytes"] or hashlib.md5(raw).hexdigest()!=f.get("md5Checksum"):
                raise ValueError("Drive integrity mismatch")
            entry["sha256"]=hashlib.sha256(raw).hexdigest()
            entry["members"],records=audit(raw,f["name"])
            entry["status"]="empty" if not entry["members"] else "inspected"
            rows.extend(records)
        except (ValueError,ET.ParseError,OSError) as exc:
            entry["status"]="error";entry["error"]=str(exc)
        results.append(entry)
        print("PREGAO_FILE "+json.dumps(entry,separators=(",",":"),ensure_ascii=False))
    # Keep every publication as provenance, do not equate revisions to new sessions.
    days={a:sorted({r["Dt"] for r in rows if r["TckrSymb"].startswith(a) and "Dt" in r}) for a in FEE_CENTS}
    result=dict(files=results,status=dict(Counter(r["status"] for r in results)),
                daily_dates=days,publication_rows=len(rows),
                fee_cents_round_trip=FEE_CENTS,tick_value_cents=TICK_CENTS,
                tick_training_approved=False,live_approved=False,
                caveat="Daily aggregates and instrument metadata are not trade-by-trade flow. Unknown members require further review.")
    Path("pregao-audit.json").write_text(json.dumps(result,indent=2,ensure_ascii=False))
    Path("pregao-daily-records.json").write_text(json.dumps(rows,ensure_ascii=False))
    print("PREGAO_SUMMARY "+json.dumps({k:v for k,v in result.items() if k!="files"},ensure_ascii=False))

if __name__=="__main__": main()
