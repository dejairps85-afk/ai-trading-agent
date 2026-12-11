"""Read B3 daily price reports, not individual trades."""
import argparse
import hashlib
import io
import json
import re
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET

NS = "{urn:bvmf.217.01.xsd}"
FIELDS = {"FrstPric":"open","MinPric":"low","MaxPric":"high",
          "LastPric":"close","TradAvrgPric":"average","RglrTxsQty":"trade_count",
          "OpnIntrst":"open_interest","AdjstdQt":"settlement",
          "PrvsAdjstdQt":"previous_settlement"}
SYMBOL = re.compile(r"(WIN[GJMQVZ]|WDO[FGHJKMNQUVXZ])[0-9]{2}")

def documents(data, depth=0):
    if depth > 2:
        raise ValueError("Unexpected archive nesting")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for info in archive.infolist():
            name = info.filename.rsplit("/", 1)[-1].upper()
            if name.endswith(".ZIP") and not name.startswith("SPRD"):
                continue
            if not name.endswith((".ZIP", ".XML")):
                continue
            if info.file_size > 128 * 1024**2:
                raise ValueError("Oversized archive member")
            if info.filename.lower().endswith(".zip"):
                yield from documents(archive.read(info), depth+1)
            elif info.filename.lower().endswith(".xml"):
                yield archive.read(info)

def read_reports(data):
    rows = {}
    for xml in documents(data):
        for report in ET.fromstring(xml).iter(NS+"PricRpt"):
            symbol = report.findtext(NS+"SctyId/"+NS+"TckrSymb")
            if not symbol or not SYMBOL.fullmatch(symbol):
                continue
            day = date.fromisoformat(report.findtext(NS+"TradDt/"+NS+"Dt")).isoformat()
            attrs = report.find(NS+"FinInstrmAttrbts")
            if attrs is None:
                continue
            row = {"date":day,"symbol":symbol}
            for tag, field in FIELDS.items():
                value = attrs.findtext(NS+tag)
                if value is not None:
                    number = Decimal(value)
                    if not number.is_finite() or number < 0:
                        raise ValueError("Invalid daily field")
                    row[field] = str(number)
            key = (day,symbol)
            if key in rows and rows[key] != row:
                raise ValueError("Conflicting daily reports: "+str(key))
            rows[key] = row
    return rows

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("archives", nargs="+", type=Path)
    args = parser.parse_args()
    rows, sources = {}, []
    for path in args.archives:
        data = path.read_bytes()
        reports = read_reports(data)
        sources.append({"file":str(path),"sha256":hashlib.sha256(data).hexdigest(),"rows":len(reports)})
        for key,row in reports.items():
            if key in rows and rows[key] != row:
                raise ValueError("Conflicting archives: "+str(key))
            rows[key] = row
    if not rows:
        raise ValueError("No WIN/WDO daily price reports found")
    print(json.dumps({"kind":"daily_summary","training_approved":False,
        "live_approved":False,"sources":sources,"rows":[rows[k] for k in sorted(rows)]},indent=2))

if __name__ == "__main__":
    main()
