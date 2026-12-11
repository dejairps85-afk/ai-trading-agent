"""Offline research export; never grants training approval."""
import os
import tempfile
from pathlib import Path
from .umdf_feature_export import export_windows
from .umdf_window_pipeline import build_windows

def save_windows(windows, destination, *, capture_sha256, template_sha256):
    destination=Path(destination)
    count=0
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",newline="\n",
                                         dir=destination.parent,delete=False) as stream:
            temporary=stream.name
            for line in export_windows(windows,capture_sha256=capture_sha256,template_sha256=template_sha256):
                stream.write(line)
                count+=1
            if not count:
                raise ValueError("Empty dataset")
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary,destination)
        return count
    finally:
        if temporary is not None:
            os.unlink(temporary)

def export_research_dataset(records, books, destination, *, capture_sha256, template_sha256, **options):
    windows=build_windows(records,books,**options)
    return save_windows(windows,destination,capture_sha256=capture_sha256,template_sha256=template_sha256)
