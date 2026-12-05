"""Offline contextual report; never an as-of trading feature."""
from .b3_context_csv import read_open_positions
from .b3_settlement_csv import read_settlements
from .b3_term_structure import settlement_curve
from .b3_roll_context import roll_context
from .b3_option_context import read_option_context

def context_report(*, family, positions_stream, settlements_stream, options_stream=None):
    positions=read_open_positions(positions_stream,family=family)["records"]
    settlements=read_settlements(settlements_stream,family=family)["records"]
    if not positions or not settlements:
        raise ValueError("Missing contextual records")
    curves=[]
    for day in sorted({r["report_date"] for r in settlements}):
        curves.append(settlement_curve((r for r in settlements if r["report_date"]==day),family=family))
    migrations=[]
    unmatched=[]
    for day in sorted({r.report_date for r in positions}):
        rows=[r for r in positions if r.report_date==day]
        # Never borrow an expiry from a later publication.
        lookup={(r["symbol"],r["security_id"]):r["expiry"] for r in settlements if r["report_date"]==day}
        missing=[r.symbol for r in rows if (r.symbol,r.security_id) not in lookup]
        if missing:
            unmatched.append(dict(report_date=day,symbols=tuple(sorted(missing))))
            continue
        expiries={r.symbol:lookup[(r.symbol,r.security_id)] for r in rows}
        migrations.append(roll_context(rows,family=family,expiries=expiries))
    options=None if options_stream is None else read_option_context(options_stream,family=family)
    return dict(family=family,positions=positions,curves=tuple(curves),
                migrations=tuple(migrations),unmatched_positions=tuple(unmatched),
                options=options,publication_time_verified=False,
                as_of_features_available=False,training_approved=False,mode="PAPER_ONLY")
