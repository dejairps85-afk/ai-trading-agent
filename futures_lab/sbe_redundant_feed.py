"""Offline redundant feed reconciliation.

Never infer session identity from matching packet numbers alone. The caller
must independently verify the channel/session association. Only complete
windows with exact overlapping payloads are returned for experimental replay.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Packet:
    channel: int
    version: int
    sequence: int
    payload: bytes


def reconcile(primary, secondary, *, channel, version, start, end,
              feed_identity_verified=False, min_overlap=32):
    if any(type(x) is not int for x in (channel,version,start,end,min_overlap)) or not 0<=channel<=255 or not 0<=version<65535 or not 0<=start<=end<2**32 or end-start>=500000 or min_overlap<1:
        raise ValueError("Invalid reconciliation window")
    def collect(packets):
        store={}
        duplicates=0
        previous=None
        for packet in packets:
            if not isinstance(packet,Packet) or (packet.channel,packet.version)!=(channel,version) or type(packet.sequence) is not int or not 0<=packet.sequence<2**32 or not isinstance(packet.payload,bytes) or not packet.payload:
                raise ValueError("Invalid packet identity or payload")
            if previous is not None and packet.sequence<previous:
                raise ValueError("Out-of-order input requires separate audit")
            previous=packet.sequence
            if not start<=packet.sequence<=end:
                continue
            if packet.sequence in store:
                if store[packet.sequence]!=packet:
                    raise ValueError("Conflicting duplicate within feed")
                duplicates+=1
            else:
                store[packet.sequence]=packet
        return store,duplicates
    a,da=collect(primary)
    b,db=collect(secondary)
    shared=set(a)&set(b)
    conflicts=sorted(s for s in shared if a[s].payload!=b[s].payload)
    expected=set(range(start,end+1))
    missing=sorted(expected-(set(a)|set(b)))
    recovered=sorted(set(b)-set(a))
    # Every contiguous repair run needs matching anchors on both sides,
    # inside the requested window. Do not infer unbounded recovery.
    unbracketed=[]
    if recovered:
        first=last=recovered[0]
        for s in recovered[1:]+[None]:
            if s is not None and s==last+1:
                last=s
                continue
            if first-1 not in shared or last+1 not in shared:
                unbracketed.append((first,last))
            if s is not None:first=last=s
    reasons=[]
    if feed_identity_verified is not True: reasons.append("feed_identity_unverified")
    if len(shared)<min_overlap: reasons.append("insufficient_overlap")
    if conflicts: reasons.append("payload_conflict")
    if missing: reasons.append("unrecovered_gap")
    if unbracketed: reasons.append("unbracketed_repair")
    ok=not reasons
    return {"replay_candidate":ok,"reasons":tuple(reasons),
            "overlap":len(shared),"primary_duplicates":da,"secondary_duplicates":db,
            "conflicts":tuple(conflicts),"missing":tuple(missing),
            "recovered":tuple(recovered),"unbracketed":tuple(unbracketed),
            "packets":tuple(a[s] if s in a else b[s] for s in range(start,end+1)) if ok else (),
            "book_continuity_verified":False,"training_approved":False,
            "live_approved":False,"mode":"PAPER_ONLY"}
