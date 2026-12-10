"""Summarize SBE audit artifacts without treating replay clocks as exchange proof."""
import re
from futures_lab.sbe_trade_dates import summarize_trade_dates, decode_local_market_date
from futures_lab.sbe_session_gate import screen_session


def review_audit(report, prior_dates=()):
    """Review only completed sample summaries, preserving raw evidence and quarantine."""
    results = []
    for sample in report.get("prefix_samples", []):
        raw = sample.get("raw_trade_date_counts", {})
        dates = summarize_trade_dates(raw)
        gate = screen_session(
            sample.get("member", ""),
            sorted(sample.get("capture_dates", {})),
            sorted(sample.get("sending_dates", {})),
            prior_dates=prior_dates,
        )
        trade_days = dates["decoded_message_counts"].get("53", {})
        stats_days = dates["decoded_message_counts"].get("56", {})
        per_contract, rejected = {}, {}
        for key, count in sample.get("candidate_trade_date_counts", {}).items():
            try:
                symbol, template, raw_date = key.split(":")
                if not re.fullmatch(r"(WIN|WDO)[FGHJKMNQUVXZ][0-9]{2}", symbol):
                    raise ValueError("Invalid symbol")
                if template not in ("53", "56") or type(count) is not int or count <= 0:
                    raise ValueError("Invalid count or template")
                day = decode_local_market_date(int(raw_date))
                counts = per_contract.setdefault(symbol, {}).setdefault(template, {})
                counts[day] = counts.get(day, 0) + count
            except (ValueError, AttributeError):
                rejected[str(key)] = count
        transaction_days = sorted({
            key.split(":", 1)[1] for key in sample.get("transaction_date_counts", {})
            if isinstance(key, str) and key.startswith("53:") and key != "53:out_of_range"
        })
        packet_count = sample.get("packets_sampled", 0)
        valid = sample.get("valid_sbe_packets", 0)
        reasons = list(gate["reasons"])
        if report.get("error") or sample.get("errors") or sample.get("field_errors"):
            reasons.append("audit_errors")
        if type(packet_count) is not int or type(valid) is not int or packet_count <= 0 or valid != packet_count:
            reasons.append("incomplete_packet_validation")
        if not trade_days:
            reasons.append("no_trade_date_evidence")
        if dates["rejected"] or rejected:
            reasons.append("invalid_date_evidence")
        if len(trade_days) != 1 or set(trade_days) != set(transaction_days):
            reasons.append("trade_transaction_date_disagreement_or_ambiguity")
        if gate["filename_date"] and set(trade_days) != {gate["filename_date"]}:
            reasons.append("trade_filename_date_disagreement_or_ambiguity")
        if set(trade_days) & set(prior_dates):
            reasons.append("previous_trade_date_observed")
        if not any(v.get("53") for v in per_contract.values()):
            reasons.append("no_candidate_contract_trade_date_evidence")
        results.append({
            "member": sample.get("member"),
            "packets_sampled": packet_count,
            "valid_sbe_packets": valid,
            "filename_date": gate["filename_date"],
            "capture_dates": gate["capture_dates"],
            "sending_dates": gate["sending_dates"],
            "trade_message_dates": trade_days,
            "statistics_message_dates": stats_days,
            "trade_transaction_dates": transaction_days,
            "candidate_contract_message_dates": per_contract,
            "rejected_date_fields": dates["rejected"],
            "rejected_candidate_fields": rejected,
            "reasons": reasons,
            "independent_session_verified": False,
            "training_approved": False,
            "live_approved": False,
        })
    return {"mode": "PAPER_ONLY", "samples": results,
            "audit_error": report.get("error"),
            "independent_session_verified": False,
            "training_approved": False, "live_approved": False}


if __name__ == "__main__":
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report")
    parser.add_argument("--prior-date", action="append", default=[])
    args = parser.parse_args()
    with open(args.report, encoding="utf-8") as f:
        print(json.dumps(review_audit(json.load(f), args.prior_date), indent=2))
