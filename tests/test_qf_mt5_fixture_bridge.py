from datetime import datetime, timezone
from unittest import TestCase

from qf016_feature_adapter import extract_features
from qf_mt5_fixture_bridge import synthetic_features

TS = int(datetime(2026, 12, 11, 12, 20, tzinfo=timezone.utc).timestamp()) * 1000


def rows(price, qty, tail_qty=51):
    return [dict(time_msc=TS, last=price, volume_real=qty, flags=32),
            dict(time_msc=TS, last=price, volume_real=tail_qty, flags=64)]


class BridgeTest(TestCase):
    def test_win_and_wdo_vectors_equal_original_direct_input(self):
        k = 9 * 3600 + 20 * 60
        for asset, full, mini, px in [
            ("WIN", "INDZ26", "WINZ26", 165015), ("WDO", "DOLF27", "WDOF27", 5760.5)
        ]:
            kw = dict(asset=asset, session="2026-12-11", contract_full=full, contract_mini=mini)
            got = synthetic_features(rows(px, 110), rows(px, 300), synthetic=True, **kw)
            ref = extract_features({k: [110, 51, 110, 0]}, {k: [300, 51, 300, 0]}, **kw)
            self.assertEqual(got, ref)
            self.assertEqual(len(got[0]), 1)
            self.assertEqual((len(got[0][0].mini_features), len(got[0][0].paired_features)), (14, 27))

    def test_fails_closed(self):
        kw = dict(asset="WIN", session="2026-12-11", contract_full="INDZ26", contract_mini="WINZ26")
        with self.assertRaises(ValueError):
            synthetic_features([], [], synthetic=False, **kw)
        for changes in (dict(flags=96), dict(volume_real=1.5), dict(last=165016),
                        dict(time_msc=TS - 86400000)):
            a = rows(165015, 300)
            a[0].update(changes)
            with self.assertRaises(ValueError):
                synthetic_features(rows(165015, 110), a, synthetic=True, **kw)

    def test_missing_full_is_abstention(self):
        records, coverage = synthetic_features([], rows(165015, 300), synthetic=True,
            asset="WIN", session="2026-12-11", contract_full="INDZ26", contract_mini="WINZ26")
        self.assertFalse(records)
        self.assertEqual(coverage["missing_full"], 1)
