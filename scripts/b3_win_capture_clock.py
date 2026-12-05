"""Join original PCAP capture times to existing replay sequences, without book reconstruction."""
import hashlib
import json
import os
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile
import dpkt
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import AuthorizedSession
from futures_lab.fast_cursor import Cursor
from futures_lab.umdf_recovery_fragments import RecoveryFragments

def main():
    root=Path("b3-data")
    prior=json.loads(Path("prior-report/win-entry-features-report.json").read_text())
    cutoff=prior["cutoff_exclusive"]
    wanted=sorted({r["sequence"] for r in json.loads((root/"pretrade-candidates.json").read_text())
                   if r["symbol"]=="WINJ25" and r["sequence"]<cutoff})
    if not wanted: raise ValueError("Empty sequence set")
    expected=json.loads((root/"incremental.zip.integrity.json").read_text())
    session=AuthorizedSession(Credentials(token=os.environ["DRIVE_ACCESS_TOKEN"]))
    path=Path("incremental.zip")
    sha=hashlib.sha256()
    size=0
    with session.get("https://www.googleapis.com/drive/v3/files/1B5CQlnrKCdbkwDhMtzgo0NVCogXBnl3h",
                     params={"alt":"media"},stream=True,timeout=120) as response:
        response.raise_for_status()
        with path.open("wb") as out:
            for chunk in response.iter_content(1024*1024):
                sha.update(chunk)
                size+=len(chunk)
                out.write(chunk)
    if sha.hexdigest()!=expected["sha256"] or size!=expected["bytes"]:
        raise ValueError("Incremental identity mismatch")
    assembler=RecoveryFragments()
    pairs=[]
    idx=0
    with ZipFile(path) as z:
        members=[i for i in z.infolist() if i.filename.lower().endswith(".pcap")]
        if len(members)!=1: raise ValueError("Expected one PCAP")
        with z.open(members[0]) as f:
            for n,(stamp,raw) in enumerate(dpkt.pcap.Reader(f),1):
                if n>5000000: raise ValueError("Capture scan limit")
                ip=dpkt.ethernet.Ethernet(raw).data
                if not isinstance(ip,dpkt.ip.IP) or not isinstance(ip.data,dpkt.udp.UDP): continue
                if (ip.dst,ip.data.dport)!=(bytes([239,90,110,2]),22001): continue
                for seq,payload in assembler.feed(bytes(ip.data.data)):
                    if seq<wanted[idx]: continue
                    if seq>wanted[idx]: raise ValueError("Missing capture sequence")
                    c=Cursor(payload)
                    if not c.pmap()[0] or c.integer()!=158: raise ValueError("Unexpected trade packet template")
                    ns=int(Decimal(str(stamp))*1000000000)
                    if pairs and ns<pairs[-1][1]: raise ValueError("Capture clock regression")
                    pairs.append((seq,ns))
                    idx+=1
                    if idx==len(wanted): break
                if idx==len(wanted): break
    if idx!=len(wanted) or assembler.dropped: raise ValueError("Incomplete capture clock")
    if pairs[-1][1]<=pairs[0][1]: raise ValueError("Degenerate capture clock")
    result=dict(source_sha256=sha.hexdigest(),cutoff_exclusive=cutoff,sequence_ns=pairs,
                clock="PCAP receive timestamp at final fragment; exchange chronology unverified",
                training_approved=False,live_approved=False)
    Path("win-capture-clock.json").write_text(json.dumps(result,separators=(",",":")))
    print("CAPTURE_CLOCK "+json.dumps(dict(count=len(pairs),span_seconds=(pairs[-1][1]-pairs[0][1])/1e9,
          source_sha256=sha.hexdigest(),cutoff_exclusive=cutoff,clock=result["clock"])))

if __name__=="__main__": main()
