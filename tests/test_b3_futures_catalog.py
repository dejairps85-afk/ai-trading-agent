import io
import unittest
from scripts.b3_futures_catalog import parse, resolve

def instrument(symbol='WDOF27', sid=100000219983, category='FutrCtrctsInf'):
    return f"""<Instrm><FinInstrmId><OthrId><Id>{sid}</Id></OthrId></FinInstrmId>
    <RptParams><RptDtAndTm><Dt>2026-12-03</Dt></RptDtAndTm></RptParams>
    <FinInstrmAttrCmon><Asst>WDO</Asst></FinInstrmAttrCmon>
    <InstrmInf><{category}><TckrSymb>{symbol}</TckrSymb>
    <TradgStartDt>2024-06-10</TradgStartDt><TradgEndDt>2026-12-30</TradgEndDt>
    <XprtnDt>2027-01-04</XprtnDt></{category}></InstrmInf></Instrm>"""

def rows(*items):
    return parse(io.BytesIO(('<Root xmlns="urn:bvmf.100.02.xsd">'+''.join(items)+'</Root>').encode()))

class FuturesCatalogTests(unittest.TestCase):
    def test_exact_session_only(self):
        catalog = {'records': rows(instrument())}
        self.assertEqual(resolve(catalog, 100000219983, '2026-12-03')['symbol'], 'WDOF27')
        self.assertIsNone(resolve(catalog, 100000219983, '2025-04-08'))
        self.assertIsNone(resolve(catalog, 100000219983, '2026-12-04'))
        self.assertIsNone(resolve(catalog, 999, '2026-12-03'))

    def test_options_excluded(self):
        self.assertEqual(rows(instrument(category='OptnOnFutrInf'), instrument(symbol='WDOF27P005800')), [])

    def test_duplicate_and_conflict(self):
        self.assertEqual(len(rows(instrument(), instrument())), 1)
        with self.assertRaises(ValueError):
            rows(instrument(), instrument(sid=2))
        with self.assertRaises(ValueError):
            rows(instrument(), instrument(symbol='WDOG27'))

    def test_invalid_dates(self):
        with self.assertRaises(ValueError):
            rows(instrument().replace('2027-01-04', '2026-01-04'))
