"""Run the example archive audit locally, without publishing exchange records."""
import argparse
import json
from .b3_context_examples import audit_examples

def summarize(result):
    output={"mode":"PAPER_ONLY","training_approved":False}
    for family in ("WIN","WDO"):
        item=result[family]
        report=item["report"]
        options=report["options"]
        output[family]=dict(positions=len(report["positions"]),
            settlements=sum(len(c["points"]) for c in report["curves"]),
            migration_reports=len(report["migrations"]),
            unmatched_positions=sum(len(r["symbols"]) for r in report["unmatched_positions"]),
            options=len(options["records"]) if options is not None else 0,
            missing_underlying=options["missing_underlying"] if options is not None else None,
            publications=item["publications"],publication_time_verified=False)
    return output

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("equities")
    parser.add_argument("currency")
    args=parser.parse_args()
    print(json.dumps(summarize(audit_examples(args.equities,args.currency)),indent=2))

if __name__=="__main__":
    main()
