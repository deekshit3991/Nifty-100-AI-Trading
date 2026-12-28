# plain loops over the raw files for four strategies in three companies; compare with named-trades.csv using `compare`
import csv, sys
from collections import defaultdict
from math import sqrt
W=("RELIANCE","TATASTEEL","INFY")
ids={r["i"]:r["symbol"] for r in csv.DictReader(open("/data/instruments.csv")) if r["symbol"] in W+("NIFTY 100",)}
bad={(ids.get(r["i"]),r["d"]) for r in csv.DictReader(open("/data/flags.csv"))}
B=defaultdict(lambda: defaultdict(dict))
for line in open("/data/bars.csv"):
    p=line.rstrip().split(",")
    if p[0] in ids and 0<=int(p[2])<24: B[ids[p[0]]][p[1]][int(p[2])]=tuple(map(float,p[3:]))
Y=defaultdict(dict)
for r in csv.DictReader(open("/data/daily.csv")):
    if r["i"] in ids: Y[ids[r["i"]]][r["d"]]=tuple(float(r[x] or 0) for x in "ohlcv")
full=sorted(d for d,x in B["NIFTY 100"].items() if len(x)==24)
def day_fee(b,s): f=min(20,b*.0003)+min(20,s*.0003); e=(b+s)*.0000317; return f+s*.00025+b*.00003+e+.18*(f+e)
def far_fee(b,s): return b*(.00115+.0000317*1.18)+s*(.001+.0000317*1.18)+15.34
def net(side,buy,sell,fee):
    first=buy*(1+side*.0005); last=sell*(1-side*.0005); other=100000/first*last
    b,s=(100000,other) if side>0 else (other,100000)
    return (s-b-fee(b,s))/100000
out=defaultdict(list)
for sym in W:
    X=B[sym]; days=[d for d in full if len(X.get(d,{}))==24 and (sym,d) not in bad]
    e9=e18=None; seen=0; closes=[]; was=None; low_before=False
    for d in days:
        x=X[d]; ema=band=vt=None; pend={}; tpv=vol=0; side_before=None
        for k in range(24):
            o,h,l,c,v=x[k]
            # act at this open
            if pend.get("ema")=="out": out["ema_day_buy"].append((sym,net(1,ema,o,day_fee))); ema=None
            if pend.get("ema")=="in": ema=o
            if pend.get("vt")=="out": out["vwap_trend_short"].append((sym,net(-1,vt,o,day_fee))); vt=None
            if pend.get("vt")=="in": vt=o
            if pend.get("band")=="out": out["band_day_buy"].append((sym,net(1,band,o,day_fee))); band=None
            new=pend.get("band")=="in"
            if new: band=o
            if band:
                lv=band*.99
                if not new and o<=lv: out["band_day_buy"].append((sym,net(1,band,o,day_fee))); band=None
                elif l<=lv: out["band_day_buy"].append((sym,net(1,band,lv,day_fee))); band=None
            pend={}
            # figures at this close
            e9=c if e9 is None else e9+(c-e9)*2/10; e18=c if e18 is None else e18+(c-e18)*2/19; seen+=1
            now=e9>e18; up=seen>54 and now and was is False; down=seen>54 and not now and was is True; was=now
            closes.append(c); w=closes[-20:]; m=sum(w)/len(w)
            sd=sqrt(sum((q-m)**2 for q in w)/(len(w)-1)) if len(w)>1 else 0
            low=len(w)>=16 and c<m-2*sd; fresh=low and not low_before; low_before=low
            tpv+=(h+l+c)/3*v; vol+=v; vw=tpv/vol; below=c<vw; turn=below and (k==1 or side_before is False); side_before=below
            if k==23:
                if ema: out["ema_day_buy"].append((sym,net(1,ema,c,day_fee)))
                if vt: out["vwap_trend_short"].append((sym,net(-1,vt,c,day_fee)))
                if band: out["band_day_buy"].append((sym,net(1,band,c,day_fee)))
                break
            if ema: 
                if down: pend["ema"]="out"
            elif up and k<=20: pend["ema"]="in"
            if vt:
                if c>vw: pend["vt"]="out"
            elif turn and 1<=k<=20: pend["vt"]="in"
            if band:
                if c>=m: pend["band"]="out"
            elif fresh and k<=20: pend["band"]="in"
    # 2-day RSI on daily bars
    ds=[d for d in sorted(Y[sym]) if d in Y["NIFTY 100"] and (sym,d) not in bad]
    g=f=0.0; gw=fw=0.0; held=None; todo=None; before=False; C=[]; n=0
    for d in ds:
        o,h,l,c,v=Y[sym][d]
        if todo=="out": out["rsi2_daily"].append((sym,net(1,held[0],o,far_fee))); held=None
        if todo=="in": held=[o,0]
        todo=None
        if held: held[1]+=1
        if C:
            ch=c-C[-1]; n+=1
            g=g*.5+max(ch,0); gw=gw*.5+1; f=f*.5+max(-ch,0); fw=fw*.5+1
        C.append(c)
        rsi=100-100/(1+(g/gw)/(f/fw)) if n>=20 and f>0 else 100
        low=rsi<10 and n>=20; fresh=low and not before; before=low
        m200=sum(C[-200:])/len(C[-200:]) if len(C)>=190 else None
        if held:
            if c>sum(C[-5:])/5 or held[1]>=10: todo="out"
        elif fresh and m200 and c>m200: todo="in"
T=defaultdict(list); names=[r["symbol"] for r in csv.DictReader(open("/data/instruments.csv")) if r["kind"]=="stock" and r["is_active"]=="t"]
for r in csv.reader(open("/data/named-trades.csv")):
    if r[0] in out and (s:=names[int(float(r[2]))]) in W: T[r[0]].append((s,float(r[5])))
for k in out:
    a,b=out[k],T[k]; same=len(a)==len(b) and max((abs(x[1]-y[1]) for x,y in zip(sorted(a),sorted(b))),default=0)
    print(k,"plain loops",len(a),f"{sum(x[1] for x in a)/len(a)*100:.4f}%","| study",len(b),f"{sum(x[1] for x in b)/len(b)*100:.4f}%","| largest difference",same)
