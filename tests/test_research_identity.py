import unittest
from decimal import Decimal as D
from futures_lab.research_identity import research_identity


class ResearchIdentityTests(unittest.TestCase):
    def options(self):
        return dict(symbol="WINV26",model_sha256="a"*64,
            capture_sha256="b"*64,template_sha256="c"*64,feature_sha256="d"*64,
            execution=dict(holding_ns=10,latency_ns=1,timeout_ns=2,quantity=1,
                tick_value=D("1"),fee_per_side=D("0.50"),slippage_ticks=1,
                max_position_loss=None))

    def test_equivalent_policy_is_stable(self):
        a=self.options()
        b=self.options()
        b["execution"]["fee_per_side"]=D("0.5000")
        b["execution"]=dict(reversed(list(b["execution"].items())))
        self.assertEqual(research_identity(**a),research_identity(**b))

    def test_artifact_and_contract_changes(self):
        a=self.options()
        for key,value in (("symbol","WDOV26"),("model_sha256","e"*64),
                ("capture_sha256","e"*64),("template_sha256","e"*64),
                ("feature_sha256","e"*64)):
            with self.subTest(key=key):
                b=dict(a,**{key:value})
                self.assertNotEqual(research_identity(**a),research_identity(**b))

    def test_execution_changes(self):
        a=self.options()
        for key,value in (("holding_ns",20),("latency_ns",2),("timeout_ns",3),
                ("quantity",2),("tick_value",D("2")),("fee_per_side",D("1")),
                ("slippage_ticks",2),("max_position_loss",D("10"))):
            with self.subTest(key=key):
                b=self.options()
                b["execution"][key]=value
                self.assertNotEqual(research_identity(**a),research_identity(**b))

    def test_invalid_metadata_rejected(self):
        a=self.options()
        with self.assertRaises(ValueError):
            research_identity(**dict(a,model_sha256="unknown"))
        del a["execution"]["latency_ns"]
        with self.assertRaises(ValueError):
            research_identity(**a)
