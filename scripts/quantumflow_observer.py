"""Local command-line observer and memory inspection; never connects to a broker."""
import argparse
import json
from pathlib import Path
from futures_lab.observer_replay_archive import replay_to_archive
from futures_lab.observer_archive import ObserverArchive

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    replay=sub.add_parser("replay")
    replay.add_argument("source",type=Path)
    replay.add_argument("database",type=Path)
    replay.add_argument("--symbol",required=True)
    replay.add_argument("--session-date",required=True)
    for option,default in (("observation-ms",1000),("latency-ms",100),("horizon-ms",1000),("flow-min",50)):
        replay.add_argument("--"+option,type=int,default=default)
    inventory=sub.add_parser("inventory")
    inventory.add_argument("database",type=Path)
    reports=sub.add_parser("reports")
    reports.add_argument("database",type=Path)
    args=parser.parse_args(argv)
    try:
        if args.command=="replay":
            result=replay_to_archive(args.source,args.database,symbol=args.symbol,session_date=args.session_date,
                response_settings={k:getattr(args,k) for k in ("observation_ms","latency_ms","horizon_ms","flow_min")})
            print(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))
            return 0 if result["report"]["structurally_valid"] else 2
        if not args.database.is_file():raise ValueError("Archive does not exist")
        archive=ObserverArchive(args.database)
        try:
            result=archive.inventory() if args.command=="inventory" else dict(reports=list(archive.reports()),order_permission=False,training_approved=False,live_approved=False)
        finally:
            archive.close()
        print(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))
        return 0
    except (OSError,ValueError,TypeError,KeyError) as exc:
        parser.exit(2,f"Observer error: {exc}\n")

if __name__=="__main__":
    raise SystemExit(main())
