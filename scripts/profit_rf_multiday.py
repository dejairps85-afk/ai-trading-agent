"""Fixed-calendar expanding-window evaluation of the QF-005 classifier."""
import argparse
import json
from pathlib import Path
from decimal import Decimal
from profit_rf_pilot import scan, examples, fit_evaluate

NOV = tuple(f'2026-11-{d:02}' for d in (11,12,13,16,17,18,19,23,24,25,26,27,30))
DEC = tuple(f'2026-12-{d:02}' for d in (1,2,3,4,7,8,9,10,11))
CALENDAR = {'WIN': DEC, 'WDO': NOV+DEC}


def contracts(asset, day):
    if asset == 'WIN':
        return 'INDZ26','WINZ26',Decimal(5)
    suffix = 'Z26' if day < '2026-11-30' else 'F27'
    return 'DOL'+suffix,'WDO'+suffix,Decimal('0.5')


def run(manifest):
    synthetic = manifest.get('synthetic')
    if type(synthetic) is not bool or (not synthetic and (
        manifest.get('research_authorized') is not True or
        not str(manifest.get('rights_reference','')).strip() or
        manifest.get('timezone') != 'America/Sao_Paulo')):
        raise ValueError('explicit research scope and timezone required')
    if set(manifest['days']) != set(NOV+DEC):
        raise ValueError('fixed inventory of 22 dates required')
    seen = set()
    for day in NOV+DEC:
        expected = {'INDZ26'}
        for asset, dates in CALENDAR.items():
            if day in dates:
                expected.update(contracts(asset,day)[:2])
        entries = manifest['days'][day]
        if set(entries) != expected:
            raise ValueError('unexpected contract inventory: '+day)
        for entry in entries.values():
            h = entry['sha256']
            if h in seen:
                raise ValueError('duplicate source hash')
            seen.add(h)
    results = {}
    for asset,dates in CALENDAR.items():
        train, daily, audits = [], [], []
        for i,day in enumerate(dates):
            full,mini,tick = contracts(asset,day)
            entries = manifest['days'][day]
            f,_,fc = scan(entries[full],day,full,tick,100)
            m,p,mc = scan(entries[mini],day,mini,tick,250)
            rows,cov = examples(f,m,p)
            audits.append({'day':day,'full':full,'mini':mini,'coverage':cov,
                           'full_labels':fc,'mini_labels':mc})
            # No evaluation before five dated sessions; no same-day training.
            if i >= 5:
                daily.append({'day':day,'training_dates':list(dates[:i]),
                              'evaluation':fit_evaluate(train,rows)})
            train.extend(rows)
        valid = [r['evaluation'] for r in daily if r['evaluation']['status']=='trained']
        means = {model:{metric:sum(r[model][metric] for r in valid)/len(valid)
                       for metric in ('accuracy','brier','log_loss')}
                 for model in ('constant_baseline','mini_only','full_and_mini')} if valid else None
        results[asset] = {'audits':audits,'daily':daily,'evaluated_days':len(valid),
                          'scheduled_evaluation_days':len(daily),'equal_day_metrics':means}
    return {'synthetic':synthetic,'research_only':True,'independent_holdout':False,
            'complete_session_verified':False,'execution_pnl_available':False,
            'promotion_approved':False,'order_permission':False,'results':results}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    args = parser.parse_args()
    print(json.dumps(run(json.loads(args.manifest.read_text(encoding='utf-8'))),indent=2))
