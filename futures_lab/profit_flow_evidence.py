"""Prespecified descriptive block screen of synthetic full/mini flow studies."""
from datetime import date
from decimal import Decimal
from math import comb
from collections.abc import Mapping
import re

from .profit_flow_protocol import audit_registered_coverage

# Fixed before observing prospective data. Not a calibrated power calculation.
BLOCK_SIZE = 5
MIN_BLOCKS = 6
MIN_OBSERVED = 10
MIN_COVERAGE = Decimal("0.80")
ALPHA = Decimal("0.05")
PAIRS = {"IND/WIN": ("IND", "WIN"), "DOL/WDO": ("DOL", "WDO")}


def _daily(report, day, pair, protocol):
    full, mini = PAIRS[pair]
    sym = report["symbol"]
    if (report.get("synthetic") is not True or report.get("session_date") != day
            or any(report.get(k) is not False for k in
                   ("training_approved", "promotion_approved", "order_permission",
                    "execution_pnl_available"))
            or not isinstance(sym, str) or not re.fullmatch(mini+r"[FGHJKMNQUVXZ][0-9]{2}", sym)
            or report["full_symbol"] != full+sym[3:]
            or report["seconds"] != protocol["primary_bucket_seconds"]
            or report["latency_seconds"] != protocol["primary_latency_seconds"]
            or report["mini_threshold"] != Decimal(protocol["mini_imbalance_threshold"])
            or tuple(report["horizons"]) != tuple(protocol["horizons_seconds"])):
        raise ValueError("incompatible synthetic primary study report")
    s = report["summary"][protocol["primary_horizon_seconds"]]
    a, b, c = (s[k] for k in ("mini_only", "full_confirmed", "not_confirmed"))
    for g in (a,b,c):
        if (any(type(g[k]) is not int or g[k] < 0 for k in ("candidates","observed","missing"))
                or g["observed"]+g["missing"] != g["candidates"]):
            raise ValueError("invalid counts")
        v = g["mean_signed_ticks"]
        if (v is None) != (g["observed"] == 0) or (v is not None and
                (not isinstance(v, Decimal) or not v.is_finite())):
            raise ValueError("invalid mean")
    if any(a[k] != b[k]+c[k] for k in ("candidates","observed","missing")):
        raise ValueError("subset counts mismatch")
    if any(g["observed"] < MIN_OBSERVED or Decimal(g["observed"])/g["candidates"] < MIN_COVERAGE
           for g in (b,c)):
        return None, "insufficient_group_coverage"
    return b["mean_signed_ticks"]-c["mean_signed_ticks"], "observed"


def screen_synthetic_flow_evidence(protocol, reports, *, synthetic):
    """Use all registered dates without compacting gaps; two primary hypotheses.

    Conditional one-sided sign test of complete five-session block means,
    Bonferroni across the two pairs even when one pair is missing. The
    sign-test assumptions are NOT verified. No significance or trading claim.
    """
    if synthetic is not True or not isinstance(reports, Mapping) or set(reports) != set(PAIRS):
        raise ValueError("both synthetic pair inventories required")
    audit_registered_coverage(protocol, ())
    dates = tuple(date.fromisoformat(s) for s in protocol["sessions"])
    result = {}
    for pair, inventory in reports.items():
        if not isinstance(inventory, Mapping):
            raise ValueError("date-indexed inventory required")
        coverage = audit_registered_coverage(protocol, inventory)
        if coverage["unregistered_dates"]:
            raise ValueError("unregistered date in study inventory")
        daily = []
        for day in dates:
            value, reason = (_daily(inventory[day],day,pair,protocol) if day in inventory
                             else (None,"missing_session"))
            daily.append({"date":day.isoformat(),"difference_ticks":value,"reason":reason})
        vals = [r["difference_ticks"] for r in daily]
        blocks = []
        for start in range(0,len(vals)-BLOCK_SIZE+1,BLOCK_SIZE):
            chunk = vals[start:start+BLOCK_SIZE]
            blocks.append(sum(chunk,Decimal(0))/BLOCK_SIZE if None not in chunk else None)
        pos = sum(v is not None and v>0 for v in blocks)
        neg = sum(v is not None and v<0 for v in blocks)
        n = pos+neg
        p = Decimal(sum(comb(n,k) for k in range(pos,n+1)))/Decimal(2**n) if n else Decimal(1)
        adjusted = min(Decimal(1),p*len(PAIRS))
        valid = [v for v in vals if v is not None]
        mean = sum(valid,Decimal(0))/len(valid) if valid else None
        reasons = []
        if len(valid) != len(dates): reasons.append("incomplete_registered_sessions")
        if n < MIN_BLOCKS: reasons.append("insufficient_nonzero_blocks")
        if mean is None or mean <= 0: reasons.append("nonpositive_mean")
        if adjusted > ALPHA: reasons.append("adjusted_p_above_alpha")
        result[pair] = {"daily":daily,"block_means_ticks":blocks,
                        "trailing_sessions":len(dates)%BLOCK_SIZE,
                        "positive_blocks":pos,"negative_blocks":neg,
                        "incomplete_blocks":blocks.count(None),"observed_sessions":len(valid),
                        "mean_difference_ticks":mean,"conditional_raw_p":p,
                        "conditional_adjusted_p":adjusted,
                        "numerical_screen_pass":not reasons,"reasons":reasons}
    return {"synthetic":True,"protocol_sha256":protocol["protocol_sha256"],
            "registered_sessions":len(dates),"block_size":BLOCK_SIZE,
            "min_nonzero_blocks":MIN_BLOCKS,"min_observed_per_group":MIN_OBSERVED,
            "min_group_coverage":MIN_COVERAGE,"alpha":ALPHA,"family_size":len(PAIRS),
            "pairs":result,"independence_verified":False,"training_approved":False,
            "promotion_approved":False,"order_permission":False,
            "execution_pnl_available":False}
