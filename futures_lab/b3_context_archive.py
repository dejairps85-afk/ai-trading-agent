"""Audit explicitly selected B3 ZIP publications without merging revisions."""
from zipfile import ZipFile
from io import TextIOWrapper
from hashlib import sha256
from contextlib import ExitStack
from .b3_context_report import context_report

def audit_context_archive(path, *, family, positions_member, settlements_member, options_member=None, encoding="utf-8-sig"):
    names=[positions_member,settlements_member]+([options_member] if options_member is not None else [])
    if len(set(names))!=len(names):
        raise ValueError("Publication members must be distinct")
    with ZipFile(path) as archive, ExitStack() as stack:
        streams=[]
        evidence=[]
        for name in names:
            matches=[i for i in archive.infolist() if i.filename==name]
            if len(matches)!=1 or not name.lower().endswith(".csv"):
                raise ValueError("Missing or ambiguous publication")
            info=matches[0]
            if not 0<info.file_size<=32*1024*1024:
                raise ValueError("Publication size outside limit")
            with archive.open(info) as raw:
                digest=sha256()
                for block in iter(lambda:raw.read(65536),b""):
                    digest.update(block)
            evidence.append(dict(member=name,sha256=digest.hexdigest(),bytes=info.file_size))
            streams.append(stack.enter_context(TextIOWrapper(archive.open(info),encoding=encoding,newline="")))
        report=context_report(family=family,positions_stream=streams[0],settlements_stream=streams[1],
                              options_stream=streams[2] if len(streams)==3 else None)
    return dict(report=report,publications=tuple(evidence),source_authenticated=False,
                training_approved=False,mode="PAPER_ONLY")
