"""Bounded visual-only charts from the existing session21 ranges.jsonl."""
from collections import defaultdict
from pathlib import Path
import json
import math

MAX_TAIL=16*1024*1024
MAX_RANGES=128
MAX_TICKS=200000


def num(v): return type(v) in (float,int) and math.isfinite(v)


def sample(path, symbols):
    """Latest response wins per timestamp, preserving same-ms multiplicity within it.
    Observed sample, not independently verified coverage or provenance.
    """
    if not path or not symbols: return None
    try:
        with Path(path).open("rb") as f:
            f.seek(0,2); size=f.tell(); offset=max(0,size-MAX_TAIL)
            f.seek(offset); raw=f.read(MAX_TAIL)
        lines=raw.split(b"\n")
        if offset: lines=lines[1:]
        lines=lines[:-1] # partial or newline terminator
        by={s:{} for s in symbols if isinstance(s,str)}
        recent={}
        seen_count=0
        for line in lines[-MAX_RANGES:]:
            r=json.loads(line)
            symbol=r["symbol"]
            if symbol not in by: continue
            if not all(num(r[k]) for k in ("received","start","end")) or r["start"]>r["end"] or not isinstance(r["rows"],list): raise ValueError("range")
            groups=defaultdict(list)
            for tick in r["rows"]:
                seen_count+=1
                if seen_count>MAX_TICKS: raise ValueError("limit")
                ts=tick["time_msc"]; flags=tick["flags"]; price=tick["last"]; vol=tick["volume_real"]
                if type(ts) is not int or ts<=0 or type(flags) is not int or not num(price) or not num(vol): raise ValueError("tick")
                if r["start"]*1000<=ts<=(r["end"]+1)*1000-1 and flags & 24 and price>0 and vol>=0:
                    groups[ts].append((price,vol,flags))
            for ts, values in groups.items(): 
                # A later response replaces the same timestamp group, never sums overlaps.
                old=by[symbol].get(ts)
                if old is None or old[0]<=r["received"]: by[symbol][ts]=(r["received"],values)
            recent[symbol]=max(r["received"],recent.get(symbol,0))
        data={}
        for s, mapping in by.items():
            ticks=[(ts,p,v,flags) for ts,(_,vals) in sorted(mapping.items()) for p,v,flags in vals]
            if not ticks: continue
            bars={}
            buy=sell=unknown=pv=volume=0.; sided=0
            for ts,p,v,flags in ticks:
                pv+=p*v;volume+=v
                minute=ts//60000*60
                bar=bars.setdefault(minute,{"time_raw":minute,"open":p,"high":p,"low":p,"close":p})
                bar["high"]=max(bar["high"],p);bar["low"]=min(bar["low"],p);bar["close"]=p
                if flags&96==32: buy+=v;sided+=1
                elif flags&96==64: sell+=v;sided+=1
                else: unknown+=v
            candles=list(bars.values())[-120:]
            # Close-based illustrative brick calculation anchored to first observed trade.
            # Explicit price points, not Profit's R notation or an execution input.
            unit=20. if s.startswith(("WIN","IND")) else 2.
            bricks=[]; anchor=ticks[0][1]; overflow=False
            for ts,p,_,_ in ticks:
                steps=int(abs(p-anchor)//unit)
                if steps>1000: overflow=True;break
                direction=1 if p>anchor else -1
                for _ in range(steps):
                    nxt=anchor+direction*unit
                    bricks.append({"time_raw":ts/1000,"open":anchor,"close":nxt,"high":max(anchor,nxt),"low":min(anchor,nxt)})
                    anchor=nxt
                    if len(bricks)>10000: overflow=True;break
                if overflow:break
            data[s]={"candles":candles,"renko":None if overflow else bricks[-120:],"brick_points":unit,
                     "ticks":len(ticks),"side_coverage":sided/len(ticks),"buy_observed":buy,"sell_observed":sell,
                     "unknown_observed":unknown,"delta_observed":buy-sell,"vwap_sample":pv/volume if volume else None,"last":ticks[-1][1],"received":recent[s]}
        return {"status":"sample","symbols":data}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return {"status":"invalid","symbols":{}}
