import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from futures_lab.umdf_dataset_export import save_windows

class DatasetExportTests(unittest.TestCase):
    def save(self,path):
        return save_windows([],path,capture_sha256="a"*64,template_sha256="b"*64)
    def test_success(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"data.jsonl"
            with patch("futures_lab.umdf_dataset_export.export_windows",return_value=iter(['{"training_approved":false}\n'])):
                self.assertEqual(self.save(p),1)
            self.assertEqual(p.read_text(),'{"training_approved":false}\n')
    def test_empty(self):
        with TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                self.save(Path(d)/"data.jsonl")
            self.assertEqual(list(Path(d).iterdir()),[])
    def test_partial_failure(self):
        def broken():
            yield "{}\n"
            raise ValueError("bad row")
        with TemporaryDirectory() as d:
            with patch("futures_lab.umdf_dataset_export.export_windows",return_value=broken()):
                with self.assertRaises(ValueError):
                    self.save(Path(d)/"data.jsonl")
            self.assertEqual(list(Path(d).iterdir()),[])
    def test_no_overwrite(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"data.jsonl"
            p.write_text("original")
            with patch("futures_lab.umdf_dataset_export.export_windows",return_value=iter(["{}\n"])):
                with self.assertRaises(FileExistsError):
                    self.save(p)
            self.assertEqual(p.read_text(),"original")
