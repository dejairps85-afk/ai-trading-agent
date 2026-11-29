"""Exploratory normalized liquidity features, not trade aggressor signals."""
from fractions import Fraction

def liquidity_features(report):
    if report.get("mode")!="PAPER_ONLY" or report.get("training_approved") is not False:
        raise ValueError("Research report required")
    changes=report["changes"]
    keys={"added","removed","increased","decreased","repriced_out","repriced_in"}
    if set(changes)!={"buy","sell"}:
        raise ValueError("Both sides required")
    result={}
    for side in ("buy","sell"):
        row=changes[side]
        if set(row)!=keys or any(type(v) is not int or v<0 for v in row.values()):
            raise ValueError("Invalid liquidity quantities")
        incoming=row["added"]+row["increased"]
        outgoing=row["removed"]+row["decreased"]
        result[side]=dict(incoming=incoming,outgoing=outgoing,
                          net=incoming-outgoing,
                          repricing_net=row["repriced_in"]-row["repriced_out"],
                          activity=incoming+outgoing)
    total=sum(v["activity"] for v in result.values())
    pressure=Fraction(result["buy"]["net"]-result["sell"]["net"],total) if total else None
    return dict(sides=result,relative_liquidity_pressure=pressure,
                execution_attribution_verified=False,training_approved=False,mode="PAPER_ONLY")
