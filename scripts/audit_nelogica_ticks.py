"""Offline CLI for auditing one authorized historical tick export.

No upload, credentials, network access, or order routing. Only an aggregate
JSON report is written; the original data remains local.
"""
import argparse
import json
from decimal import Decimal
from pathlib import Path
from futures_lab.nelogica_tick_export import audit_export

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv",type=Path)
    p.add_argument("mapping",type=Path)
    p.add_argument("report",type=Path)
    args=p.parse_args(argv)
    try:
        if args.report.resolve() in (args.csv.resolve(),args.mapping.resolve()):
            raise ValueError("Report cannot overwrite a source file")
        settings=json.loads(args.mapping.read_text(encoding="utf-8"))
        required={"columns","symbol","session_date","tick_size","side_map","date_format","time_format"}
        optional={"delimiter","decimal","encoding","timezone","response_settings"}
        if not isinstance(settings,dict) or not required<=set(settings) or set(settings)-required-optional:
            raise ValueError("Invalid mapping fields")
        if not isinstance(settings["tick_size"],str):raise ValueError("Tick size must be an exact decimal string")
        settings["tick_size"]=Decimal(settings["tick_size"])
        result=audit_export(args.csv,**settings)
        with args.report.open("x",encoding="utf-8") as f:
            json.dump(result,f,indent=2,ensure_ascii=False,allow_nan=False)
            f.write("\n")
        print(json.dumps({"structurally_valid":result["structurally_valid"],"rows":result["rows"],"accepted_rows":result["accepted_rows"],"training_approved":False,"live_approved":False}))
        return 0 if result["structurally_valid"] else 2
    except (OSError,ValueError,TypeError,ArithmeticError) as exc:
        p.exit(2,f"Audit failed: {exc}\n")

if __name__=="__main__":
    raise SystemExit(main())
