import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
from futures_lab.b3_context_archive import audit_context_archive

class ArchiveTests(unittest.TestCase):
    def test_selected_publications(self):
        p=b"RptDt;TckrSymb;SctyId;OpnIntrst;VartnOpnIntrst;DataSts\n2023-06-09;WINM23;42;100;-2;I\n"
        s=b"RptDt;TckrSymb;SctyId;XprtnDt;AdjstdQt;PrvsAdjstdQt;DataSts;AdjstdQtStin\n2023-06-12;WINM23;42;2023-06-14;117532;117000;I;F\n"
        with TemporaryDirectory() as d:
            path=Path(d)/"sample.zip"
            with ZipFile(path,"w") as z:
                z.writestr("p.csv",p)
                z.writestr("s.csv",s)
                z.writestr("revision.csv",s.replace(b";I;F",b";N;F"))
            r=audit_context_archive(path,family="WIN",positions_member="p.csv",settlements_member="s.csv")
            self.assertEqual(r["publications"][0]["sha256"],sha256(p).hexdigest())
            self.assertEqual(r["report"]["migrations"],())
            self.assertFalse(r["training_approved"])
            with self.assertRaises(ValueError):
                audit_context_archive(path,family="WIN",positions_member="p.csv",settlements_member="missing.csv")
