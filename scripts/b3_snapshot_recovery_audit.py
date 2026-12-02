"""Bounded recovery wire inventory, without assuming incremental sequence semantics."""
import json, struct, socket, hashlib
from collections import Counter
from pathlib import Path
from zipfile import ZipFile
import xml.etree.ElementTree as ET
import dpkt
from futures_lab.fast_cursor import Cursor
from futures_lab.umdf_recovery_fragments import RecoveryFragments
from futures_lab.fast_xml_registry import load_decoders

def main():
    root=Path("b3-data")
    with ZipFile(root/"templates.zip") as z:
        xml=z.read("templates-5.1.19.xml")
    schema={int(t.attrib["id"]):t.attrib.get("name","") for t in ET.fromstring(xml).iter()
            if t.tag.split("}")[-1]=="template" and "id" in t.attrib}
    counts=Counter()
    errors=Counter()
    destinations=Counter()
    samples={}
    decoded=Counter()
    dates=Counter()
    entry_types=Counter()
    offer_fields=Counter()
    securities=Counter()
    offer_samples=[]
    boundaries={}
    framing=Counter()
    framing_examples={}
    decoders={}
    frames=0
    assembler=RecoveryFragments()
    with ZipFile(root/"snapshot.zip") as z:
        members=[i for i in z.infolist() if i.filename.lower().endswith(".pcap")]
        if len(members)!=1:
            raise ValueError("Expected one recovery PCAP")
        with z.open(members[0]) as f:
            for frames,(_,raw) in enumerate(dpkt.pcap.Reader(f),1):
                try:
                    ip=dpkt.ethernet.Ethernet(raw).data
                    if not isinstance(ip,dpkt.ip.IP) or not isinstance(ip.data,dpkt.udp.UDP):
                        continue
                    dest=f"{socket.inet_ntoa(ip.dst)}:{ip.data.dport}"
                    destinations[dest]+=1
                    data=bytes(ip.data.data)
                    seq,a,b,size=struct.unpack(">IHHH",data[:10])
                    key=f"{a}:{b}:size_match={size==len(data)-10}"
                    framing[key]+=1
                    if key not in framing_examples and len(framing_examples)<100:
                        framing_examples[key]=dict(sequence=seq,header=data[:10].hex(),udp_bytes=len(data),declared_size=size)
                    for seq,payload in assembler.feed(data):
                        c=Cursor(payload)
                        if not c.pmap()[0]:
                            raise ValueError("Implicit template")
                        tid=c.integer()
                        counts[tid]+=1
                        if tid not in decoders:
                            try:
                                decoders[tid]=load_decoders(xml,[tid])[tid]
                            except (ValueError,KeyError,NotImplementedError) as exc:
                                decoders[tid]=None
                                errors[f"template {tid}: {exc}"]+=1
                        if decoders[tid] is not None:
                            try:
                                msg=decoders[tid](payload,max_sequence_entries=250000)
                            except (ValueError,KeyError,TypeError,IndexError,OverflowError) as exc:
                                errors[f"decode {tid}: {str(exc)[:120]}"]+=1
                                continue
                            decoded[tid]+=1
                            if len(samples.get(tid,[]))<3:
                                samples.setdefault(tid,[]).append(dict(sequence=seq,destination=dest,message=msg))
                            if tid==159:
                                sid=str(msg.get("SecurityID"))
                                securities[sid]+=1
                                dates[str(msg.get("SendingTime"))[:8]]+=1
                                boundary=msg.get("LastMsgSeqNumProcessed")
                                if type(boundary) is int:
                                    old=boundaries.get(sid,[boundary,boundary])
                                    boundaries[sid]=[min(old[0],boundary),max(old[1],boundary)]
                                for entry in msg.get("MDEntries") or []:
                                    kind=str(entry.get("MDEntryType"))
                                    entry_types[kind]+=1
                                    if kind in ("0","1"):
                                        for field in ("OrderID","MDEntryPx","MDEntrySize","MDEntryPositionNo","MDEntryDate"):
                                            if entry.get(field) is not None:
                                                offer_fields[field]+=1
                                        if len(offer_samples)<12:
                                            offer_samples.append(dict(security_id=sid,boundary=boundary,entry=entry))
                except (ValueError,KeyError,TypeError,IndexError,struct.error,dpkt.UnpackError) as exc:
                    errors[str(exc)[:160]]+=1
                if frames>=500000:
                    break
    report=dict(frames=frames,template_names=schema,template_counts=counts,
                destinations=destinations,errors=errors,samples=samples,
                framing=framing,framing_examples=framing_examples,dropped_fragments=assembler.dropped,
                decoded=decoded,dates=dates,entry_types=entry_types,offer_fields=offer_fields,
                securities=securities,boundaries=boundaries,offer_samples=offer_samples,
                pending_fragment=assembler.pending is not None,
                template_sha256=hashlib.sha256(xml).hexdigest(),
                order_book_reconstructed=False,training_approved=False,live_approved=False)
    (root/"snapshot-audit.json").write_text(json.dumps(report,default=str,indent=2))
    print(json.dumps(dict(frames=frames,counts=counts,destinations=destinations,errors=errors,decoded=decoded,dates=dates,entry_types=entry_types,offer_fields=offer_fields,security_count=len(securities),offer_samples=offer_samples[:3],dropped_fragments=assembler.dropped,pending_fragment=assembler.pending is not None),default=str))
if __name__=="__main__":
    main()
