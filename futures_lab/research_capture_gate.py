"""Capture eligibility screen; never grants training or live authorization."""
import re


def screen_capture(report):
    """Require independently verified provenance before further ML review."""
    reasons = []
    for field in ("capture_fully_verified", "provenance_verified",
                  "catalog_verified", "decoder_verified"):
        if report.get(field) is not True:
            reasons.append(field)
    if report.get("capture_kind") != "production":
        reasons.append("production_origin_unverified")
    dates = report.get("date_audit")
    if not isinstance(dates, dict) or dates.get("date_consistent") is not True:
        reasons.append("date_consistency")
    for field in ("failures", "template_compile_errors"):
        if report.get(field) not in ([], {}, 0, ()):
            reasons.append(field)
    for field in ("capture_sha256", "template_sha256"):
        digest = report.get(field)
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            reasons.append(field)
    return {"eligible_for_review": not reasons, "reasons": tuple(reasons),
            "mode": "PAPER_ONLY", "training_approved": False,
            "live_approved": False}
