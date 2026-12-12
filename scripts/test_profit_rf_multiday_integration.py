"""End-to-end artificial CSV fixture for the fixed QF-007 inventory."""
import csv
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from profit_rf_pilot import digest, START
import profit_rf_multiday as m


def artificial_manifest(root):
    days = {}
    for i, day in enumerate(m.NOV + m.DEC):
        symbols = {'INDZ26'}
        for asset, dates in m.CALENDAR.items():
            if day in dates:
                symbols.update(m.contracts(asset, day)[:2])
        entries = {}
        for symbol in sorted(symbols):
            tick = Decimal(5) if symbol.startswith(('WIN', 'IND')) else Decimal('0.5')
            path = root / (day + '_' + symbol + '.csv')
            with path.open('w', encoding='cp1252', newline='') as f:
                writer = csv.writer(f, delimiter=';')
                for k in reversed(range(180)):
                    t = START + k * 10 + 1
                    price = tick * (10000 + (k % 7) + i)
                    qty = 50 + ((k * 19 + i) % 400)
                    label = 'Buyer' if (k + i) % 3 else 'Seller'
                    writer.writerow([symbol, date.fromisoformat(day).strftime('%m/%d/%Y'),
                                     f'{t//3600:02}:{t//60%60:02}:{t%60:02}',
                                     'artificial_buyer', str(price), qty, 'artificial_seller', label])
            entries[symbol] = {'path': str(path), 'sha256': digest(path), 'rows': 180}
        days[day] = entries
    return {'synthetic': True, 'days': days}


class MultidayIntegration(unittest.TestCase):
    def test_actual_csv_and_forest_pipeline(self):
        with TemporaryDirectory() as tmp:
            manifest = artificial_manifest(Path(tmp))
            self.assertEqual(sum(map(len, manifest['days'].values())), 75)
            report = m.run(manifest)
            self.assertTrue(report['synthetic'])
            self.assertFalse(report['promotion_approved'])
            self.assertFalse(report['order_permission'])
            for asset, count in [('WIN', 4), ('WDO', 17)]:
                result = report['results'][asset]
                self.assertEqual(result['evaluated_days'], count)
                self.assertEqual(result['scheduled_evaluation_days'], count)
                for fold, row in enumerate(result['daily']):
                    self.assertEqual(row['training_dates'], list(m.CALENDAR[asset][:fold+5]))
                    self.assertTrue(all(day < row['day'] for day in row['training_dates']))
                    ev = row['evaluation']
                    self.assertEqual(ev['status'], 'trained')
                    self.assertEqual(ev['train'], 178 * (fold+5))
                    self.assertEqual(ev['test'], 178)
                    self.assertGreater(ev['train_positive'], 0)
                    self.assertLess(ev['train_positive'], ev['train'])
                    for name in ('constant_baseline', 'mini_only', 'full_and_mini'):
                        self.assertTrue(0 <= ev[name]['accuracy'] <= 1)
                        self.assertTrue(0 <= ev[name]['brier'] <= 1)
                        self.assertGreaterEqual(ev[name]['log_loss'], 0)
            self.assertEqual(report['results']['WDO']['daily'][-1]['day'], '2026-12-11')

    def test_modified_csv_rejected(self):
        with TemporaryDirectory() as tmp:
            manifest = artificial_manifest(Path(tmp))
            path = Path(manifest['days'][m.DEC[0]]['WINZ26']['path'])
            with path.open('a') as f:
                f.write('tampered\n')
            with self.assertRaisesRegex(ValueError, 'source hash mismatch'):
                m.run(manifest)


if __name__ == '__main__':
    unittest.main()
