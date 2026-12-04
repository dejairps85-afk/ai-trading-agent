"""Full classic PCAP clock inventory; no book replay or fitting."""
import hashlib, json, os, struct
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from zipfile import ZipFile
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import AuthorizedSession

def scan(f):
    header=f.read(24)
    formats={bytes.fromhex('d4c3b2a1'):('<',1000000),bytes.fromhex('a1b2c3d4'):('>',1000000),bytes.fromhex('4d3cb2a1'):('<',1000000000),bytes.fromhex('a1b23c4d'):('>',1000000000)}
    endian,scale=formats[header[:4]]
    snap=struct.unpack_from(endian+'I',header,16)[0]
    days=Counter()
    n=0
    low=high=first=last=None
    regressions=0
    tz=ZoneInfo('America/Sao_Paulo')
    cached_sec=None
    while True:
        h=f.read(16)
        if not h: break
        if len(h)!=16: raise ValueError('truncated record header')
        sec,frac,size,wire=struct.unpack(endian+'IIII',h)
        if frac>=scale or size>snap or size>wire: raise ValueError('invalid record')
        if len(f.read(size))!=size: raise ValueError('truncated payload')
        stamp=sec*1000000000+frac*(1000000000//scale)
        if n==0: first=low=high=stamp
        else:
            regressions+=stamp<last
            low=min(low,stamp)
            high=max(high,stamp)
        last=stamp
        n+=1
        if sec!=cached_sec:
            day=datetime.fromtimestamp(sec,tz).date().isoformat()
            cached_sec=sec
        days[day]+=1
    if not n: raise ValueError('empty capture')
    def iso(ns):
        return datetime.fromtimestamp(ns//1000000000,timezone.utc).isoformat()
    return dict(records=n,first_ns=first,last_ns=last,min_ns=low,max_ns=high,first_utc=iso(first),last_utc=iso(last),span_seconds=(high-low)/1e9,local_calendar_days=dict(days),clock_regressions=regressions,clock='PCAP receive time; not certified exchange session',instrument_counts_verified=False)

def main():
    session=AuthorizedSession(Credentials(token=os.environ['DRIVE_ACCESS_TOKEN']))
    path=Path('incremental.zip')
    sha=hashlib.sha256()
    with session.get('https://www.googleapis.com/drive/v3/files/1B5CQlnrKCdbkwDhMtzgo0NVCogXBnl3h',params={'alt':'media'},stream=True,timeout=120) as response:
        response.raise_for_status()
        with path.open('wb') as out:
            for chunk in response.iter_content(1024*1024):
                sha.update(chunk)
                out.write(chunk)
    if sha.hexdigest()!='177e856bc7e9c4c4726464d5cec8d4de4282d8b68968b1a0d5582cead549f8f8': raise ValueError('source identity mismatch')
    with ZipFile(path) as z:
        members=z.infolist()
        if len(members)!=1 or members[0].file_size!=6960352846: raise ValueError('unexpected archive')
        with z.open(members[0]) as f:
            result=scan(f)
        result.update(member=members[0].filename,source_sha256=sha.hexdigest(),complete=True,training_approved=False,live_approved=False)
    Path('mbo-clock-audit.json').write_text(json.dumps(result,indent=2))
    print('MBO_FULL_AUDIT '+json.dumps(result))
if __name__=='__main__': main()
