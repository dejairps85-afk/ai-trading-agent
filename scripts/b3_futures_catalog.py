import argparse
import hashlib
import io
import json
import re
import zipfile
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

NS = '{urn:bvmf.100.02.xsd}'

def parse(stream):
    records = {}
    symbols = {}
    for _, node in ET.iterparse(stream, events=('end',)):
        if node.tag != NS + 'Instrm':
            continue
        def get(path):
            return node.findtext('/'.join(NS + p for p in path.split('/')))
        asset = get('FinInstrmAttrCmon/Asst')
        prefix = 'InstrmInf/FutrCtrctsInf/'
        symbol = get(prefix + 'TckrSymb')
        if asset in ('WIN', 'WDO', 'IND', 'DOL') and symbol and re.fullmatch(asset + '[FGHJKMNQUVXZ][0-9]{2}', symbol):
            sid = int(get('FinInstrmId/OthrId/Id'))
            ref, start, end, expiry = [date.fromisoformat(get(p)) for p in ('RptParams/RptDtAndTm/Dt', prefix+'TradgStartDt', prefix+'TradgEndDt', prefix+'XprtnDt')]
            if sid <= 0 or not start <= end <= expiry:
                raise ValueError('Invalid instrument metadata: '+symbol)
            row = dict(security_id=sid, symbol=symbol, asset=asset, reference_date=str(ref), trading_start=str(start), trading_end=str(end), expiry=str(expiry))
            key = (str(ref), sid)
            skey = (str(ref), symbol)
            if (key in records and records[key] != row) or (skey in symbols and symbols[skey] != sid):
                raise ValueError('Conflicting instrument metadata: '+symbol)
            records[key] = row
            symbols[skey] = sid
        node.clear()
    return sorted(records.values(), key=lambda r: (r['reference_date'], r['symbol']))

def read_catalog(path):
    raw = Path(path).read_bytes()
    with zipfile.ZipFile(io.BytesIO(raw)) as outer:
        members = [n for n in outer.namelist() if re.fullmatch(r'IN\d{6}\.zip', n)]
        if len(members) != 1:
            raise ValueError('Expected one IN archive')
        inner_raw = outer.read(members[0])
    with zipfile.ZipFile(io.BytesIO(inner_raw)) as inner:
        names = [n for n in inner.namelist() if n.startswith('BVBG.028.02_') and n.endswith('.xml')]
        if len(names) != 1:
            raise ValueError('Expected one BVBG.028.02 XML')
        with inner.open(names[0]) as stream:
            rows = parse(stream)
    if not rows:
        raise ValueError('Empty futures catalog')
    return dict(source_sha256=hashlib.sha256(raw).hexdigest(), inner_sha256=hashlib.sha256(inner_raw).hexdigest(), records=rows, historical_mapping_verified=False, training_approved=False)

def resolve(catalog, security_id, session_date):
    # Never backdate a later reference snapshot or infer continuity across dates.
    matches = [r for r in catalog['records'] if r['security_id']==security_id and r['reference_date']==session_date and r['trading_start']<=session_date<=r['trading_end']]
    return matches[0] if len(matches)==1 else None

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('archive')
    args = p.parse_args()
    print(json.dumps(read_catalog(args.archive), indent=2))
