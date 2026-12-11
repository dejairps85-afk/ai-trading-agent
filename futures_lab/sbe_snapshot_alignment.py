"""Conservative synchronization plan for a decoded SBE snapshot.

Uses the snapshot's incremental packet anchor, not its recovery packet
sequence. Packet identities and full channel coverage must be verified by
the caller. This module does not mutate a book or certify provenance.
"""
from .sbe_snapshot import SnapshotHeader


def _uint(value, bits):
    return type(value) is int and 0 <= value < (1 << bits)


def plan_alignment(snapshot, packets, *, channel_identity_verified=False):
    """Packets are (sequence_version, packet_sequence) in capture order.

    Only accept a consecutive suffix in the snapshot's sequence version.
    Do not silently skip duplicate packets, resets, gaps or other versions.
    The caller must buffer full channel packets, not just target orders.
    """
    if not isinstance(snapshot, SnapshotHeader):
        raise ValueError("Decoded snapshot header required")
    reasons=[]
    replay_indices=[]
    previous=None
    anchor=snapshot.packet_sequence
    version=snapshot.sequence_version
    if not _uint(anchor,32) or not _uint(version,16) or version==65535:
        reasons.append("invalid_snapshot_anchor")
    if channel_identity_verified is not True:
        reasons.append("channel_identity_unverified")
    for index, item in enumerate(packets):
        if not isinstance(item,(tuple,list)) or len(item)!=2 or not _uint(item[0],16) or not _uint(item[1],32):
            reasons.append("invalid_packet_identity")
            break
        v,seq=item
        if v!=version:
            reasons.append("sequence_version_mismatch")
            break
        if previous is not None and seq!=previous+1:
            reasons.append("packet_sequence_discontinuity")
            break
        previous=seq
        if seq<=anchor:
            continue
        if not replay_indices and seq!=anchor+1:
            reasons.append("missing_first_incremental_packet")
            break
        replay_indices.append(index)
    if not replay_indices:
        reasons.append("no_post_snapshot_packets")
    return {"alignment_candidate":not reasons,"reasons":tuple(reasons),
            "replay_indices":tuple(replay_indices) if not reasons else (),
            "snapshot_packet_sequence":anchor,"snapshot_sequence_version":version,
            "book_continuity_verified":False,"training_approved":False,
            "live_approved":False,"mode":"PAPER_ONLY"}
