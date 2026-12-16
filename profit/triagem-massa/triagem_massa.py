#!/usr/bin/env python3
"""Triagem em massa WIN/WDO fora do Profit, anti-overfit.

Entrada CSV por ativo com colunas:
timestamp,open,high,low,close,volume[,aggression_buy,aggression_sell,contract]
Timestamp em America/Sao_Paulo (naive) ou com timezone. Barras M1/M2/M5.
Sinal causal no fechamento da barra i; entrada no open i+1.
Stop/alvo intrabar conservador: se ambos na mesma barra, stop primeiro.
Custos: WIN R$1,00/trade, WDO R$2,40/trade; slippage 1 tick/perna.
Selecao preferencial pre-setembro do ano mais recente com >=6 meses;
pos-setembro e apenas regime/holdout reportado, nao escolhe parametro.
Sem dados reais suficientes, nao inventa resultado.
"""
from __future__ import annotations
import argparse, itertools, json, math, os, sys
from dataclasses import asdict, dataclass
from pathlib import Path
import numpy as np
import pandas as pd

ASSETS={
 "WIN":{"tick":5.0,"point_value":0.20,"cost":1.0},
 "WDO":{"tick":0.5,"point_value":10.0,"cost":2.40},
}

@dataclass(frozen=True)
class Variant:
    family:str; fast:int; slow:int; channel:int; adx_min:float
    imbalance:float; horizon:int; target_ticks:int; stop_ticks:int
    max_trades:int; start:str="09:15"; end_entry:str="13:45"; flat:str="14:00"
    @property
    def id(self): return "_".join(map(str,[self.family,self.fast,self.slow,self.channel,int(self.adx_min),str(self.imbalance).replace('.',''),self.horizon,self.target_ticks,self.stop_ticks,self.max_trades]))

def variants(limit:int|None=None):
    out=[]
    # Familias limitadas; grade gera milhares, mas parametros sao discretos/coarse.
    for fam in ["ema_cross","ema_vwap","breakout","pullback","aggression","aggression_vwap"]:
        for fast,slow in [(5,21),(9,21),(9,50),(21,50)]:
            for channel in [10,20,30]:
                for adx in [0,15,20,25]:
                    for imb in ([0.15,0.20,0.30,0.40] if "aggression" in fam else [0.0]):
                        for horizon in [5,10,20,30]:
                            for tgt,stp in [(10,5),(20,10),(30,15),(20,20),(30,20)]:
                                for mt in [3,5,10]:
                                    out.append(Variant(fam,fast,slow,channel,adx,imb,horizon,tgt,stp,mt))
    if limit and limit < len(out):
        # amostragem estratificada deterministica por toda a grade/familias
        idx=np.linspace(0,len(out)-1,limit).round().astype(int)
        return [out[i] for i in sorted(set(idx))]
    return out

def ema(s,p): return s.ewm(span=p,adjust=False,min_periods=p).mean()
def atr_adx(df,p=14):
    h,l,c=df.high,df.low,df.close; pc=c.shift(1)
    tr=pd.concat([h-l,(h-pc).abs(),(l-pc).abs()],axis=1).max(axis=1)
    atr=tr.ewm(alpha=1/p,adjust=False,min_periods=p).mean()
    up=h.diff(); dn=-l.diff()
    pdm=np.where((up>dn)&(up>0),up,0.0); mdm=np.where((dn>up)&(dn>0),dn,0.0)
    atr_s=atr.replace(0,np.nan)
    pdi=100*pd.Series(pdm,index=df.index).ewm(alpha=1/p,adjust=False).mean()/atr_s
    mdi=100*pd.Series(mdm,index=df.index).ewm(alpha=1/p,adjust=False).mean()/atr_s
    dx=100*(pdi-mdi).abs()/(pdi+mdi).replace(0,np.nan)
    return atr,dx.ewm(alpha=1/p,adjust=False,min_periods=p).mean()

def prepare(df):
    df=df.copy(); df["timestamp"]=pd.to_datetime(df["timestamp"],utc=False)
    if getattr(df["timestamp"].dt,"tz",None) is not None:
        df["timestamp"]=df["timestamp"].dt.tz_convert("America/Sao_Paulo").dt.tz_localize(None)
    for c in ["open","high","low","close","volume"]: df[c]=pd.to_numeric(df[c],errors="coerce")
    for c in ["aggression_buy","aggression_sell"]:
        if c not in df: df[c]=np.nan
        df[c]=pd.to_numeric(df[c],errors="coerce")
    df=df.dropna(subset=["timestamp","open","high","low","close"]).sort_values("timestamp")
    df=df[~df.timestamp.duplicated(keep="last")].reset_index(drop=True)
    df["date"]=df.timestamp.dt.date; df["month"]=df.timestamp.dt.to_period("M").astype(str)
    df["time"]=df.timestamp.dt.strftime("%H:%M")
    typ=(df.high+df.low+df.close)/3; vol=df.volume.fillna(0).clip(lower=0)
    df["vwap"]=(typ*vol).groupby(df.date).cumsum()/vol.groupby(df.date).cumsum().replace(0,np.nan)
    df["atr"],df["adx"]=atr_adx(df)
    for p in [5,9,21,50]: df[f"ema{p}"]=ema(df.close,p)
    for ch in [10,20,30]:
        df[f"hh{ch}"]=df.high.shift(1).rolling(ch).max(); df[f"ll{ch}"]=df.low.shift(1).rolling(ch).min()
    tot=df.aggression_buy+df.aggression_sell
    df["imbalance"]=(df.aggression_buy-df.aggression_sell)/tot.replace(0,np.nan)
    return df

def signals(df,v:Variant):
    fast=df[f"ema{v.fast}"]; slow=df[f"ema{v.slow}"]; trend=np.sign(fast-slow)
    sig=pd.Series(0,index=df.index,dtype=float)
    if v.family=="ema_cross":
        sig=np.where((fast>slow)&(fast.shift(1)<=slow.shift(1)),1,np.where((fast<slow)&(fast.shift(1)>=slow.shift(1)),-1,0))
    elif v.family=="ema_vwap":
        sig=np.where((trend>0)&(df.close>df.vwap)&(df.close.shift(1)<=df.vwap.shift(1)),1,
            np.where((trend<0)&(df.close<df.vwap)&(df.close.shift(1)>=df.vwap.shift(1)),-1,0))
    elif v.family=="breakout":
        sig=np.where(df.close>df[f"hh{v.channel}"],1,np.where(df.close<df[f"ll{v.channel}"],-1,0))
    elif v.family=="pullback":
        # rompimento recente + retorno a EMA rapida na direcao da tendencia
        recent_up=(df.close>df[f"hh{v.channel}"]).rolling(10).max()>0
        recent_dn=(df.close<df[f"ll{v.channel}"]).rolling(10).max()>0
        sig=np.where(recent_up&(trend>0)&(df.low<=fast)&(df.close>fast),1,
            np.where(recent_dn&(trend<0)&(df.high>=fast)&(df.close<fast),-1,0))
    elif v.family in ["aggression","aggression_vwap"]:
        persist=(np.sign(df.imbalance)==np.sign(df.imbalance.shift(1)))&(np.sign(df.imbalance)==np.sign(df.imbalance.shift(2)))
        base=np.where((df.imbalance>=v.imbalance)&persist,1,np.where((df.imbalance<=-v.imbalance)&persist,-1,0))
        if v.family=="aggression_vwap":
            base=np.where(((base>0)&(df.close>=df.vwap)&(trend>=0))|((base<0)&(df.close<=df.vwap)&(trend<=0)),base,0)
        sig=base
    sig=pd.Series(sig,index=df.index).fillna(0)
    if v.adx_min>0: sig=np.where(df.adx>=v.adx_min,sig,0)
    sig=np.where((df.time>=v.start)&(df.time<=v.end_entry),sig,0)
    return pd.Series(sig,index=df.index).fillna(0)

def backtest(df,asset,v:Variant,slip_ticks=1):
    cfg=ASSETS[asset]; sig=signals(df,v).to_numpy()
    o,h,l,c=[df[x].to_numpy(float) for x in ["open","high","low","close"]]
    dates=df.date.to_numpy(); times=df.time.to_numpy(); months=df.month.to_numpy()
    trades=[]; i=0; day=None; count=0; day_pnl=0.0
    while i < len(df)-1:
        if dates[i]!=day: day=dates[i]; count=0; day_pnl=0.0
        if sig[i]==0 or count>=v.max_trades or day_pnl<=-250 or dates[i+1]!=day:
            i+=1; continue
        side=int(sig[i]); entry_idx=i+1
        entry=o[entry_idx]+side*slip_ticks*cfg["tick"]
        target=entry+side*v.target_ticks*cfg["tick"]; stop=entry-side*v.stop_ticks*cfg["tick"]
        exit_idx=None; exit_price=None; reason="horizon"
        last=min(len(df)-1,entry_idx+v.horizon)
        for j in range(entry_idx,last+1):
            if dates[j]!=day or times[j]>=v.flat:
                exit_idx=max(entry_idx,j-1); exit_price=c[exit_idx]; reason="flat"; break
            hit_stop=(l[j]<=stop if side>0 else h[j]>=stop)
            hit_tgt=(h[j]>=target if side>0 else l[j]<=target)
            if hit_stop: exit_idx=j; exit_price=stop; reason="stop"; break
            if hit_tgt: exit_idx=j; exit_price=target; reason="target"; break
        if exit_idx is None: exit_idx=last; exit_price=c[last]
        exit_price=exit_price-side*slip_ticks*cfg["tick"]
        pnl=side*(exit_price-entry)*cfg["point_value"]-cfg["cost"]
        trades.append({"date":str(day),"month":months[entry_idx],"side":side,"entry_idx":entry_idx,"exit_idx":exit_idx,"pnl":pnl,"reason":reason})
        count+=1; day_pnl+=pnl; i=exit_idx+1
    return pd.DataFrame(trades)

def metrics(trades,all_dates):
    if trades.empty:
        return {"trades":0,"net":0.0,"pf":0.0,"win_rate":0.0,"avg":0.0,"max_dd":0.0,"days":0,"pos_days":0,"daily_mean":0.0,"daily_t":0.0,"p_value":1.0}
    pnl=trades.pnl; wins=pnl[pnl>0].sum(); losses=-pnl[pnl<0].sum()
    daily=trades.groupby("date").pnl.sum().reindex([str(d) for d in all_dates],fill_value=0)
    eq=pnl.cumsum(); dd=(eq-eq.cummax()).min()
    sd=daily.std(ddof=1); t=daily.mean()/(sd/math.sqrt(len(daily))) if sd>0 and len(daily)>1 else 0.0
    # aproximacao normal bilateral; apenas triagem, nao prova estatistica
    p=math.erfc(abs(t)/math.sqrt(2)) if t else 1.0
    return {"trades":int(len(trades)),"net":float(pnl.sum()),"pf":float(wins/losses) if losses else 999.0,
      "win_rate":float((pnl>0).mean()),"avg":float(pnl.mean()),"max_dd":float(dd),
      "days":int((daily!=0).sum()),"pos_days":int((daily>0).sum()),"daily_mean":float(daily.mean()),
      "daily_t":float(t),"p_value":float(p)}

def split_frames(df):
    """Selecao: >=6 meses pre-setembro do ano mais recente possivel.
    Holdout: ultimos 20% cronologicos da selecao. Pos-setembro: regime separado."""
    years=sorted(df.timestamp.dt.year.unique(),reverse=True)
    for y in years:
        pre=df[(df.timestamp.dt.year==y)&(df.timestamp.dt.month<9)]
        months=pre.month.nunique()
        if months>=6:
            dates=sorted(pre.date.unique()); cut=dates[int(len(dates)*0.8)]
            train=pre[pre.date<cut]; hold=pre[pre.date>=cut]
            post=df[(df.timestamp.dt.year==y)&(df.timestamp.dt.month>=9)]
            return train,hold,post,f"pre_setembro_{y}_{months}_meses"
    # fallback transparente: primeiros 80% / ultimos 20%, marcado insuficiente p/ criterio
    dates=sorted(df.date.unique()); cut=dates[int(len(dates)*0.8)] if len(dates)>5 else dates[-1]
    return df[df.date<cut],df[df.date>=cut],df.iloc[0:0],"insuficiente_6_meses_pre_setembro"

def monthly(trades):
    if trades.empty: return {}
    return {str(k):{"trades":int(len(g)),"net":float(g.pnl.sum())} for k,g in trades.groupby("month")}

def run(asset,path,outdir,limit=None):
    raw=pd.read_csv(path); df=prepare(raw)
    train,hold,post,regime=split_frames(df)
    vs=variants(limit); rows=[]
    # walk-forward simples: 3 blocos cronologicos dentro do treino
    train_dates=sorted(train.date.unique()); folds=[]
    if len(train_dates)>=30:
        for k in range(3):
            a=train_dates[int(len(train_dates)*k/3)]; b=train_dates[int(len(train_dates)*(k+1)/3)-1]
            folds.append(train[(train.date>=a)&(train.date<=b)])
    for v in vs:
        if "aggression" in v.family and df[["aggression_buy","aggression_sell"]].isna().all().all():
            continue
        tr=backtest(train,asset,v); m=metrics(tr,sorted(train.date.unique()))
        if m["trades"]<30: continue
        fold_nets=[]
        for f in folds:
            ft=backtest(f,asset,v); fold_nets.append(float(ft.pnl.sum()) if not ft.empty else 0.0)
        ho=backtest(hold,asset,v); hm=metrics(ho,sorted(hold.date.unique())) if len(hold) else metrics(pd.DataFrame(),[])
        po=backtest(post,asset,v) if len(post) else pd.DataFrame(); pm=metrics(po,sorted(post.date.unique())) if len(post) else metrics(pd.DataFrame(),[])
        slip2=metrics(backtest(train,asset,v,2),sorted(train.date.unique()))
        robust=(m["net"]>0 and m["pf"]>1.1 and hm["net"]>0 and sum(x>0 for x in fold_nets)>=2 and slip2["net"]>0)
        score=(m["daily_t"]+hm["daily_t"]+sum(1 if x>0 else -1 for x in fold_nets)
               -abs(m["max_dd"])/max(250.0,abs(m["net"])+1))
        rows.append({**asdict(v),"variant":v.id,"asset":asset,"regime":regime,
          **{f"train_{k}":val for k,val in m.items()},**{f"holdout_{k}":val for k,val in hm.items()},
          **{f"postsep_{k}":val for k,val in pm.items()},"fold_nets":json.dumps(fold_nets),
          "train_slip2_net":slip2["net"],"robust":robust,"score":score,
          "monthly_train":json.dumps(monthly(tr)),"monthly_holdout":json.dumps(monthly(ho))})
    res=pd.DataFrame(rows)
    if not res.empty:
        # correcao multiplos testes sobre p do treino: Bonferroni e BH
        n=len(res); res["p_bonferroni"]=(res.train_p_value*n).clip(upper=1)
        order=res.train_p_value.rank(method="first"); res["p_bh"]=(res.train_p_value*n/order).clip(upper=1)
        res=res.sort_values(["robust","score"],ascending=False)
    outdir.mkdir(parents=True,exist_ok=True)
    res.to_csv(outdir/f"triagem_{asset}.csv",index=False)
    summary={"asset":asset,"source":str(path),"rows":int(len(df)),"start":str(df.timestamp.min()),"end":str(df.timestamp.max()),
      "months":int(df.month.nunique()),"regime":regime,"variants_generated":len(vs),"variants_evaluated_min30":int(len(res)),
      "robust":int(res.robust.sum()) if not res.empty else 0,
      "top":res.head(20).to_dict("records") if not res.empty else []}
    (outdir/f"resumo_{asset}.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding="utf-8")
    return summary

def self_test(outdir):
    rng=np.random.default_rng(7); rows=[]
    for d in pd.bdate_range("2026-01-05",periods=140):
        price=100000.0
        for minute in pd.date_range(d+pd.Timedelta(hours=9,minutes=15),periods=285,freq="min"):
            ret=rng.normal(0,20); o=price; c=price+ret; h=max(o,c)+abs(rng.normal(0,10)); l=min(o,c)-abs(rng.normal(0,10))
            rows.append([minute,o,h,l,c,1000,600,400]); price=c
    p=outdir/"fixture_sintetica_NAO_RESULTADO.csv"; outdir.mkdir(parents=True,exist_ok=True)
    pd.DataFrame(rows,columns=["timestamp","open","high","low","close","volume","aggression_buy","aggression_sell"]).to_csv(p,index=False)
    s=run("WIN",p,outdir,limit=200)
    assert s["variants_generated"]==200
    print("SELF-TEST OK (fixture sintetica, nao e resultado de mercado):",s["variants_evaluated_min30"],"variantes >=30 trades")

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--win"); ap.add_argument("--wdo")
    ap.add_argument("--out",default=str(Path(__file__).parent/"resultados")); ap.add_argument("--limit",type=int)
    ap.add_argument("--self-test",action="store_true"); a=ap.parse_args(); out=Path(a.out)
    if a.self_test: self_test(out); return
    if not a.win and not a.wdo: ap.error("informe --win e/ou --wdo, ou --self-test")
    for asset,path in [("WIN",a.win),("WDO",a.wdo)]:
        if path: print(json.dumps(run(asset,path,out,a.limit),indent=2,ensure_ascii=False)[:4000])
if __name__=="__main__": main()
