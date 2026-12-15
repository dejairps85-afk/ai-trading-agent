"""QF-008 exploratory flow features and abstention; no execution or promotion."""
import argparse
import json
import math
from pathlib import Path

from profit_rf_pilot import START, END, scan
from profit_rf_multiday import CALENDAR, NOV, DEC, contracts

CUTS = (.60, .65, .70, .75)


def base(a, side):
    total = a[0]+a[1]
    return [side*(a[0]-a[1])/total, math.log1p(total), side*(a[2]-a[3])/total]


def history(bins, k, side):
    """Volume speed, not trade count; gaps explicitly masked, no future bins."""
    now = bins[k]
    current = now[0]+now[1]
    out = [math.log1p(current/10)]
    persistence = 0
    contiguous = True
    for j in range(3):
        a = bins.get(k-10*j)
        present = a is not None
        total = a[0]+a[1] if present else 0
        imbalance = side*(a[0]-a[1])/total if total else 0
        if contiguous and present and imbalance > 0:
            persistence += 1
        else:
            contiguous = False
        if j:
            out.extend([int(present), imbalance, math.log1p(total/10),
                        math.log1p(current/10)-math.log1p(total/10) if present else 0])
    return out+[persistence]


def examples(full, mini, prices):
    rows=[]
    cov=dict(mini_candidates=0,missing_full=0,missing_endpoint=0)
    for k,a in sorted(mini.items()):
        d=a[0]-a[1]; v=a[0]+a[1]
        if abs(d)*5<v or k+21>=END: continue
        side=1 if d>0 else -1
        cov['mini_candidates']+=1
        b=full.get(k)
        if b is None:
            cov['missing_full']+=1; continue
        if k+11 not in prices or k+21 not in prices:
            cov['missing_endpoint']+=1; continue
        p,q=prices[k+11]; r,s=prices[k+21]
        x=base(a,side)+[side]; y=x+base(b,side)
        z=x+history(mini,k,side)
        rows.append((x,y,z,z+base(b,side)+history(full,k,side),int(side*(r*q-p*s)>0)))
    cov['usable']=len(rows)
    return rows,cov


def selective(labels, probabilities):
    """Only accept the original direction; low probability means abstain, not reverse."""
    if len(labels)!=len(probabilities) or not len(labels):
        raise ValueError('nonempty aligned predictions required')
    if any(y not in (0,1) for y in labels) or any(not math.isfinite(p) or not 0<=p<=1 for p in probabilities):
        raise ValueError('invalid labels or probabilities')
    result={}
    for cut in CUTS:
        ix=[i for i,p in enumerate(probabilities) if p>=cut]
        hits=sum(int(labels[i]) for i in ix)
        result[str(cut)]={'accepted':len(ix),'eligible':len(labels),'hits':hits,
                          'coverage':len(ix)/len(labels),
                          'hit_rate':hits/len(ix) if ix else None}
    return result


def fit(train,test):
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import accuracy_score,brier_score_loss,log_loss
    y=[r[-1] for r in train]; z=[r[-1] for r in test]
    if min(len(y),len(z))<50 or len(set(y))!=2:
        return {'status':'insufficient','train':len(y),'test':len(z)}
    def score(p):
        return {'accuracy':float(accuracy_score(z,[int(v>=.5) for v in p])),
                'brier':float(brier_score_loss(z,p)), 'log_loss':float(log_loss(z,p,labels=[0,1])),
                'selective':selective(z,p)}
    result={'status':'trained','train':len(y),'test':len(z),
            'constant':score([sum(y)/len(y)]*len(z))}
    for i,name in enumerate(('mini_original','paired_original','mini_extended','paired_extended')):
        model=RandomForestClassifier(n_estimators=100,max_depth=4,min_samples_leaf=30,random_state=42,n_jobs=2)
        model.fit([r[i] for r in train],y)
        result[name]=score(model.predict_proba([r[i] for r in test])[:,1])
    return result


def run(manifest):
    synthetic=manifest.get('synthetic')
    if type(synthetic) is not bool or (not synthetic and (manifest.get('research_authorized') is not True
            or not str(manifest.get('rights_reference','')).strip() or manifest.get('timezone')!='America/Sao_Paulo')):
        raise ValueError('research scope and timezone required')
    if set(manifest['days'])!=set(NOV+DEC): raise ValueError('fixed 22 dates required')
    seen=set()
    for day,entries in manifest['days'].items():
        expected={'INDZ26'}
        for asset,dates in CALENDAR.items():
            if day in dates: expected.update(contracts(asset,day)[:2])
        if set(entries)!=expected: raise ValueError('contract inventory mismatch')
        for e in entries.values():
            if e['sha256'] in seen: raise ValueError('duplicate hash')
            seen.add(e['sha256'])
    results={}
    for asset,dates in CALENDAR.items():
        train=[]; daily=[]; audits=[]
        for i,day in enumerate(dates):
            full,mini,tick=contracts(asset,day); e=manifest['days'][day]
            f,_,_=scan(e[full],day,full,tick,100)
            m,p,_=scan(e[mini],day,mini,tick,250)
            rows,cov=examples(f,m,p)
            audits.append({'day':day,'coverage':cov})
            if i>=5:
                daily.append({'day':day,'training_dates':list(dates[:i]),'evaluation':fit(train,rows)})
            train.extend(rows)
        results[asset]={'daily':daily,'audits':audits}
    return {'synthetic':synthetic,'exploratory':True,'independent_holdout':False,
            'threshold_selection':False,'probability_calibrated':False,'execution_pnl_available':False,
            'promotion_approved':False,'order_permission':False,'results':results}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    args=parser.parse_args()
    print(json.dumps(run(json.loads(args.manifest.read_text(encoding='utf-8'))),indent=2))
