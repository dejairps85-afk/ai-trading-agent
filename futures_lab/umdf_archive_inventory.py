"""Read-only ZIP/PCAP preflight; no extraction or training approval."""
import argparse
import json
import struct
from pathlib import Path
from zipfile import ZipFile, BadZipFile

def inspect_archive(path):
    path=Path(path)
    report=dict(name=path.name,bytes=path.stat().st_size,members=[],training_approved=False)
    try:
        with ZipFile(path) as z:
            for member in z.infolist():
                if member.is_dir():
                    continue
                item=dict(name=member.filename,bytes=member.file_size,crc32=f"{member.CRC:08x}")
                if member.filename.lower().endswith(".pcap"):
                    with z.open(member) as stream:
                        header=stream.read(24)
                    magic=header[:4]
                    endian={bytes.fromhex("d4c3b2a1"):"<",bytes.fromhex("a1b2c3d4"):">",bytes.fromhex("4d3cb2a1"):"<",bytes.fromhex("a1b23c4d"):">"}.get(magic)
                    item["pcap_header_valid"]=bool(endian and len(header)==24)
                    if item["pcap_header_valid"]:
                        item["link_type"]=struct.unpack(endian+"I",header[20:24])[0]
                report["members"].append(item)
        report["status"]="pcap_found" if any(x.get("pcap_header_valid") for x in report["members"]) else "no_valid_pcap_header"
    except (BadZipFile, OSError, RuntimeError, EOFError) as exc:
        report["status"]="unreadable"
        report["error"]=str(exc)
    report["full_crc_verified"]=False
    return report

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    args=parser.parse_args()
    if not args.folder.is_dir():
        parser.error("Folder does not exist")
    print(json.dumps([inspect_archive(p) for p in sorted(args.folder.glob("*.zip"))],indent=2))

if __name__=="__main__":
    main()
