"""Read-only QF016 integration equivalence on one manifest-bound session.
No fitting, broker, orders, or execution PnL. Only aggregate output.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

from profit_rf_multiday import CALENDAR, contracts
from qf016_feature_adapter import scan_sources, extract_features, attach_labels
from qf016_cost_aware_rf import examples

def compare_session(manifest_path, expected_sha256, asset, day):
    raw = Path(manifest_path).read_bytes()
    if not isinstance(expected_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("independently pinned manifest SHA256 required")
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("manifest hash mismatch")
    manifest = json.loads(raw.decode("utf-8-sig"))
    if (type(manifest.get("synthetic")) is not bool
        or manifest.get("research_authorized") is not True
        or not isinstance(manifest.get("rights_reference"), str)
        or not manifest["rights_reference"].strip()
        or manifest.get("timezone") != "America/Sao_Paulo"):
        raise ValueError("source authorization and timezone required")
    if asset not in CALENDAR or day not in CALENDAR[asset]:
        raise ValueError("session not in original QF007 calendar")
    full, mini, tick = contracts(asset, day)
    entries = manifest["days"][day]
    fe, me = entries[full], entries[mini]
    if fe["sha256"] == me["sha256"]:
        raise ValueError("duplicate pair source")
    # The original parser checks both SHA256 and count, and each row's
    # contract/date. Keep the price map in this call, not caller-supplied.
    f, _, fc = scan_sources(fe, day, full, tick, 100)
    m, prices, mc = scan_sources(me, day, mini, tick, 250)
    meta = dict(asset=asset, session=day, contract_mini=mini, contract_full=full)
    records, cov = extract_features(f, m, **meta)
    rows, labels = attach_labels(records, prices, tick=tick, **meta)
    reference, rcov = examples(f, m, prices, asset, tick)
    if [row[:3] for row in rows] != reference:
        raise ValueError("original vector/label equivalence failed")
    for key in ("candidates", "missing_full", "overlap"):
        if cov[key] != rcov[key]:
            raise ValueError("coverage mismatch: " + key)
    for key in ("missing_endpoint", "eligible"):
        if labels[key] != rcov[key]:
            raise ValueError("label coverage mismatch: " + key)
    if not rows:
        raise ValueError("empty comparison is not evidence")
    digest = hashlib.sha256(json.dumps(rows, allow_nan=False,
                            separators=(",", ":")).encode()).hexdigest()
    return {**meta, "synthetic": manifest["synthetic"], "manifest_sha256": expected_sha256,
            "source_sha256": {full: fe["sha256"], mini: me["sha256"]},
            "source_counts": {full: fc, mini: mc},
            "coverage": {**cov, **labels}, "rows_sha256": digest,
            "equivalent": True, "research_only": True, "fit_performed": False,
            "execution_pnl_available": False, "order_permission": False,
            "complete_session_verified": False}

def _self_test():
    import csv
    import tempfile
    import unittest
    from datetime import date

    class T(unittest.TestCase):
        def test_both_assets_and_wrong_source(self):
            day = "2026-12-11"
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                entries = {}
                for asset in ("WIN", "WDO"):
                    full, mini, tick = contracts(asset, day)
                    for symbol in (full, mini):
                        path = root / (symbol + ".csv")
                        rows = [[symbol, date.fromisoformat(day).strftime("%m/%d/%Y"),
                                 "09:20:" + second, "B", str(tick * px),
                                 "300", "S", "Buyer"]
                                for second, px in (("21", 34003), ("11", 34001), ("01", 34000))]
                        with path.open("w", encoding="cp1252", newline="") as file:
                            csv.writer(file, delimiter=";").writerows(rows)
                        entries[symbol] = dict(path=str(path), rows=len(rows),
                            sha256=hashlib.sha256(path.read_bytes()).hexdigest())
                manifest = dict(synthetic=True, research_authorized=True,
                    rights_reference="artificial fixture", timezone="America/Sao_Paulo",
                    days={day: entries})
                path = root / "manifest.json"
                def save():
                    path.write_text(json.dumps(manifest), encoding="utf-8")
                    return hashlib.sha256(path.read_bytes()).hexdigest()
                h = save()
                for asset in ("WIN", "WDO"):
                    result = compare_session(path, h, asset, day)
                    self.assertTrue(result["equivalent"])
                    self.assertEqual(result["coverage"]["eligible"], 1)
                    self.assertFalse(result["fit_performed"])
                with self.assertRaises(ValueError):
                    compare_session(path, "0"*64, "WIN", day)
                # Even a newly hashed manifest cannot relabel another contract.
                entries["WINZ26"] = entries["WDOF27"]
                with self.assertRaises(ValueError):
                    compare_session(path, save(), "WIN", day)
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(T))
    return 0 if result.wasSuccessful() else 1

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--manifest")
    p.add_argument("--manifest-sha256")
    p.add_argument("--asset", choices=("WIN", "WDO"))
    p.add_argument("--session")
    a = p.parse_args()
    if a.self_test:
        raise SystemExit(_self_test())
    if not all((a.manifest, a.manifest_sha256, a.asset, a.session)):
        p.error("manifest, manifest-sha256, asset and session required")
    print(json.dumps(compare_session(a.manifest, a.manifest_sha256, a.asset, a.session),
                     indent=2, allow_nan=False))
