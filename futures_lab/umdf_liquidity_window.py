"""Sequence-based exploratory liquidity windows; not wall-clock intervals."""
from itertools import islice
from .umdf_liquidity_features import liquidity_features

def liquidity_window(reports):
    rows=tuple(islice(reports,10001))
    if not 1<=len(rows)<=10000:
        raise ValueError("Invalid window length")
    sid=rows[0]["security_id"]
    snapshot_id=rows[0].get("snapshot_id")
    if type(snapshot_id) is not str or not snapshot_id:
        raise ValueError("Snapshot identity required")
    if type(sid) is not int or sid<=0:
        raise ValueError("Invalid instrument")
    totals={side:dict(added=0,removed=0,increased=0,decreased=0,repriced_out=0,repriced_in=0) for side in ("buy","sell")}
    previous=None
    for row in rows:
        if row.get("snapshot_id")!=snapshot_id:
            raise ValueError("Snapshot discontinuity")
        seq=row["sequence"]
        if type(row["security_id"]) is not int or row["security_id"]!=sid or type(seq) is not int or not 0<=seq<2**32:
            raise ValueError("Invalid instrument or sequence")
        if previous is not None and seq!=(previous+1)%2**32:
            raise ValueError("Sequence discontinuity")
        liquidity_features(row)
        for side in totals:
            for key in totals[side]:
                totals[side][key]+=row["changes"][side][key]
        previous=seq
    result=liquidity_features(dict(changes=totals,mode="PAPER_ONLY",training_approved=False))
    return dict(result,security_id=sid,snapshot_id=snapshot_id,first_sequence=rows[0]["sequence"],
                last_sequence=previous,observations=len(rows),
                wire_sequence_verified=False,session_continuity_verified=False,
                wall_clock_verified=False)
