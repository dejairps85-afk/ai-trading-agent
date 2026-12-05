"""Bounded cross-feed session/catalog audit; no fitting or replay."""
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile
import dpkt
from futures_lab.fast_cursor import Cursor
from futures_lab.fast_xml_registry import load_decoders
from futures_lab.umdf_recovery_fragments import RecoveryFragments

def audit(path, xml, limit):
    dates, counts, errors = Counter(), Counter(), Counter()
    symbols, conflicts = {}, set()
    decoders = load_decoders(xml,[156,158])
    assemblers = {}
    with ZipFile(path) as z:
        members=[i for i in z.infolist() if i.filename.lower().endswith(".pcap")]
        if len(members)!=1:
            raise ValueError("Expected one PCAP")
        with z.open(members[0]) as f:
            for n,(_,raw) in enumerate(dpkt.pcap.Reader(f),1):
                if n>limit: break
                try:
                    ip=dpkt.ethernet.Ethernet(raw).data
                    if not isinstance(ip,dpkt.ip.IP) or not isinstance(ip.data,dpkt.udp.UDP): continue
                    key=(ip.src,ip.dst,ip.data.sport,ip.data.dport)
                    a=assemblers.setdefault(key,RecoveryFragments())
                    for seq,payload in a.feed(bytes(ip.data.data)):
                        c=Cursor(payload)
                        if not c.pmap()[0]: raise ValueError("Implicit template")
                        tid=c.integer()
                        counts[tid]+=1
                        if tid not in decoders: continue
                        msg=decoders[tid](payload,max_sequence_entries=250000)
                        dates[str(msg.get("SendingTime"))[:8]]+=1
                        if tid==156:
                            for e in msg["RelatedSym"]:
                                sid,sym=str(e["SecurityID"]),e["Symbol"]
                                if sid in symbols and symbols[sid]!=sym: conflicts.add(sid)
                                symbols[sid]=sym
                except (ValueError,KeyError,TypeError,IndexError,dpkt.UnpackError) as exc:
                    errors[str(exc)[:120]]+=1
    return dict(dates=dates,templates=counts,errors=errors,symbols=symbols,conflicts=sorted(conflicts))

def main():
    root=Path("b3-data")
    with ZipFile(root/"templates.zip") as z:
        xml=z.read("templates-5.1.19.xml")
    report={name:audit(root/(name+".zip"),xml,100000) for name in ("catalog","incremental")}
    report["snapshot_reference_date"]="20261015"
    report["session_date_match_candidate"]=set(report["incremental"]["dates"])=={"20261015"}
    report["training_approved"]=False
    report["live_approved"]=False
    (root/"session-catalog.json").write_text(json.dumps(report,indent=2))
    print(json.dumps({k:{**v,"symbols":{s:n for s,n in v["symbols"].items() if n.startswith(("WIN","WDO"))}} if isinstance(v,dict) else v for k,v in report.items()}))
if __name__=="__main__":
    main()
