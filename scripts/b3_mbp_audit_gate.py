"""Capture inventory gate; never certifies exchange sessions or approves live use."""
import json
import sys
from datetime import date

def candidates(report, excluded):
    out = []
    for archive, members in report.items():
        for m in members:
            if m.get("status") != "pcap audited" or m.get("regressions") != 0 or m.get("records", 0) <= 0:
                continue
            dates = m.get("capture_dates", [])
            if len(dates) != 1:
                continue
            day = date.fromisoformat(dates[0]).isoformat()
            if day in excluded:
                continue
            out.append(dict(member=m["member"], capture_date=day, records=m["records"], crc=m["crc"], exchange_session_verified=False, eligible_for_backtest=False))
    return out

def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        report = json.load(f)
    excluded = {"2026-10-15", *sys.argv[2:]}
    print(json.dumps(dict(candidates=candidates(report, excluded), excluded=sorted(excluded), live_approved=False, requires_fast_decode=True), indent=2))

if __name__ == "__main__":
    main()
