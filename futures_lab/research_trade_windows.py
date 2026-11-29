"""Event-order experiments; no claim of authenticated chronological order."""
from fractions import Fraction
from itertools import islice
from .research_exploratory import describe_candidates

def event_samples(trades, *, window=100, threshold_ticks=1, feature_set='original'):
    if feature_set not in ('original','path_v2'):
        raise ValueError('Unknown feature set')
    if type(window) is not int or not 2<=window<=1000:
        raise ValueError("Invalid window")
    if type(threshold_ticks) is not int or threshold_ticks<1:
        raise ValueError("Invalid threshold")
    rows=tuple(islice(trades,100001))
    describe_candidates(rows)
    result=[]
    for start in range(0,len(rows)-2*window+1,window):
        end=start+window
        current=rows[start:end]
        future=rows[end:end+window]
        prices=[t.ticks for t in current]
        volume=sum(t.quantity for t in current)
        vwap=Fraction(sum(t.ticks*t.quantity for t in current),volume)
        change=future[-1].ticks-prices[-1]
        path=sum(abs(b-a) for a,b in zip(prices,prices[1:]))
        inputs=(prices[-1]-prices[0],max(prices)-min(prices),volume,
                Fraction(volume,window),Fraction(prices[-1])-vwap,path,
                max(t.quantity for t in current),
                Fraction(sum(t.quantity==1 for t in current),window))
        if feature_set=='path_v2':
            inputs=inputs[:3]+(Fraction(prices[-1]-prices[0],path) if path else Fraction(0),)+inputs[4:]
        result.append(dict(start=start,end=end,label_end=end+window,
            inputs=inputs,
            target=1 if change>=threshold_ticks else -1 if change<=-threshold_ticks else 0))
    return dict(samples=tuple(result),feature_names=('price_change','price_range','volume',('mean_quantity' if feature_set=='original' else 'signed_path_efficiency'),'vwap_distance','absolute_price_path','max_quantity','single_contract_fraction'),purpose="EXPLORATORY_ONLY",
                order_basis="capture_event_order",provenance_verified=False,
                training_approved=False,performance_evidence=False,mode="PAPER_ONLY")
