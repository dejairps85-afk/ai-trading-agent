"""Exploratory fixed-block extraction for B3 SBE schema 2 revision 17.

Offsets are from the pinned official XML audited in run 48446040864.
Raw fields are not normalized orders; price scaling, enum semantics, snapshot
recovery, sequence continuity and production provenance require separate review.
"""
import struct

SCHEMA_SHA256 = "b055b9a948756ab795f0f6f645a571094cacb85133e091e94440b812e17503c4"
# (offset, width) within the fixed body; retain unsigned wire bit patterns.
FIELDS = {
    50: {"security_id": (0, 8), "match_event": (8, 1), "update_action": (9, 1),
         "entry_type": (10, 1), "price_raw": (12, 8), "quantity_raw": (20, 8),
         "insert_time_ns": (36, 8), "order_id": (44, 8), "report_sequence": (52, 4),
         "transaction_time_ns": (56, 8), "previous_quantity_raw": (64, 8)},
    51: {"security_id": (0, 8), "match_event": (8, 1), "entry_type": (10, 1),
         "quantity_raw": (16, 8), "order_id": (24, 8), "transaction_time_ns": (32, 8),
         "report_sequence": (40, 4), "price_raw": (44, 8)},
    53: {"security_id": (0, 8), "match_event": (8, 1), "trading_session": (9, 1),
         "trade_condition": (10, 2), "price_raw": (12, 8), "quantity_raw": (20, 8),
         "trade_id": (28, 4), "trade_date_raw": (40, 2), "transaction_time_ns": (44, 8),
         "report_sequence": (52, 4)},
    55: {"security_id": (0, 8), "aggressor_side": (10, 1), "price_raw": (12, 8),
         "quantity_raw": (20, 8), "hidden_quantity_raw": (28, 8),
         "cancel_quantity_raw": (36, 8), "aggressor_time_ns": (44, 8),
         "report_sequence": (52, 4), "transaction_time_ns": (56, 8)},
}


def decode_fixed_message(message, *, schema_sha256):
    """Decode exactly one framed message, rejecting incompatible schema or lengths."""
    if schema_sha256 != SCHEMA_SHA256:
        raise ValueError("Unverified schema digest")
    if not isinstance(message, bytes) or len(message) < 12:
        raise ValueError("Short or invalid message")
    length, encoding, block, template, schema, revision = struct.unpack_from("<6H", message)
    if encoding != 0xeb50 or (schema, revision) != (2, 17):
        raise ValueError("Unsupported wire encoding or schema")
    if length != len(message) or block > length - 12:
        raise ValueError("Invalid message framing")
    fields = FIELDS.get(template)
    if fields is None:
        return None
    if any(offset + width > block for offset, width in fields.values()):
        raise ValueError("Truncated fixed block")
    body = message[12:12+block]
    result = {name: int.from_bytes(body[offset:offset+width], "little")
              for name, (offset, width) in fields.items()}
    if result["security_id"] == 0:
        raise ValueError("Missing security ID")
    return dict(result, template_id=template, mode="PAPER_ONLY",
                semantics_verified=False, training_approved=False, live_approved=False)
