"""Recover a single deflated PCAP local ZIP member; never certify partial data."""
import argparse
import hashlib
import json
import struct
import zlib
from pathlib import Path

def recover(source, destination):
    source, destination = Path(source), Path(destination)
    digest = hashlib.sha256()
    written = 0
    decoder = zlib.decompressobj(-15)
    error = None
    with source.open("rb") as inp:
        header = inp.read(30)
        sig, version, flags, method, mt, md, crc, compressed, size, nl, xl = struct.unpack("<4s5H3I2H", header)
        if sig != b"PK\x03\x04" or method != 8 or flags & 1:
            raise ValueError("Unsupported ZIP local header")
        name = inp.read(nl).decode("utf-8")
        if not name.lower().endswith(".pcap"):
            raise ValueError("Expected PCAP member")
        inp.read(xl)
        with destination.open("xb") as out:
            while not decoder.eof:
                chunk = inp.read(65536)
                if not chunk:
                    break
                try:
                    while chunk:
                        data = decoder.decompress(chunk, 1024*1024)
                        chunk = decoder.unconsumed_tail
                        written += len(data)
                        if written > 16*1024**3:
                            raise RuntimeError("Recovery size limit exceeded")
                        digest.update(data)
                        out.write(data)
                        if decoder.eof:
                            break
                except zlib.error as exc:
                    error = str(exc)
                    break
    return dict(member=name, recovered_bytes=written, sha256=digest.hexdigest(),
                deflate_complete=decoder.eof, error=error,
                provenance_verified=False, training_approved=False, live_approved=False)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("destination")
    args = parser.parse_args()
    report = recover(args.source, args.destination)
    print(json.dumps(report, indent=2))
    Path(args.destination+".recovery.json").write_text(json.dumps(report, indent=2))
