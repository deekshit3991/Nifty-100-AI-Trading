# plain loops over the raw files for all six strategies except the ranking, in five companies; compared with six-trades.csv
import csv
from collections import defaultdict
from math import sqrt
W=("RELIANCE","TATASTEEL","INFY","SBIN","BEL")
ids={r["i"]:r["symbol"] for r in csv.DictReader(open("/data/instruments.csv")) if r["symbol"] in W+("NIFTY 100",)}
Y=defaultdict(dict)
for r in csv.DictReader(open("/data/daily.csv")):
    if r["i"] in ids: Y[ids[r["i"]]][r["d"]]=tuple(float(r[x] or 0) for x in "ohlcv")
for i,d,kind in csv.reader(open("/data/flags.csv")):  # earlier prices of a demerged company are scaled
    if kind=="demerger" and i in ids:
        X=Y[ids[i]]; f=X[d][0]/X[max(q for q in X if q<d)][3]
        for q in X:
            if q<d: X[q]=tuple(x*f for x in X[q][:4])+X[q][4:]
days=sorted(Y["NIFTY 100"]); known=days[199]
def avg(x): return sum(x)/len(x)
def wild(xs,n):  # Wilder's average, started on the first value
    out=[];e=None
    for k,x in enumerate(xs):
        e=x if e is None else e+(x-e)/n
        out.append(e if k+1>=2*n else None)
    return out
def fee(b,s): return b*(.00115+.0000317*1.18)+s*(.001+.0000317*1.18)+15.34
mine=defaultdict(list)
for sym in W:
    ds=[d for d in days if d in Y[sym]]; assert ds==days
    o,h,l,c,v=zip(*(Y[sym][d] for d in ds)); n=len(ds)
    tr=[h[0]-l[0]]+[max(h[k]-l[k],abs(h[k]-c[k-1]),abs(l[k]-c[k-1])) for k in range(1,n)]; atr=wild(tr,14)
    def rsi(p):
        u=wild([max(c[k]-c[k-1],0) for k in range(1,n)],p); w=wild([max(c[k-1]-c[k],0) for k in range(1,n)],p)
        return [None]+[None if a is None or a+b==0 else 100*a/(a+b) for a,b in zip(u,w)]
    r2,r14=rsi(2),rsi(14)
    up=[h[k]-h[k-1] for k in range(1,n)]; dn=[l[k-1]-l[k] for k in range(1,n)]
    P=wild([a if a>b and a>0 else 0 for a,b in zip(up,dn)],14); M=wild([b if b>a and b>0 else 0 for a,b in zip(up,dn)],14)
    dx=[abs(a-b)/(a+b)*100 for a,b in zip(P,M) if a is not None]; A=wild(dx,14); adx=[None]*(n-len(A))+A
    ma=lambda p,k: avg(c[k-p+1:k+1]) if k+1>=p else None
    m20,m50,m200=([ma(p,k) for k in range(n)] for p in (20,50,200))
    bw=[None]*n
    for k in range(19,n):
        w=c[k-19:k+1]; m=avg(w); bw[k]=4*sqrt(sum((x-m)**2 for x in w)/19)/m
    tight=[False]*n
    for k in range(19+125,n):
        w=bw[k-125:k+1]; tight[k]=sum(x<bw[k] for x in w)+(1+sum(x==bw[k] for x in w))/2<=.2*126
    golden=set(); recent=-99
    for k in range(200,n):
        crossed=any(m50[q]>m200[q] and m200[q-1] and m50[q-1]<=m200[q-1] for q in range(max(200,k-9),k+1))
        if crossed and m50[k]>m200[k] and c[k]>max(m50[k],m200[k]) and adx[k]>20:
            if k-recent>10: golden.add(k)
            recent=k
    for name in ("breakout","pullback","contraction","reversion","averages"):
        k=199
        while k<n-1:
            hi=max(h[k-20:k]); loud=v[k]>1.5*avg(v[k-20:k]); sig=False
            if m200[k]:
                if name=="breakout": sig=c[k]>m50[k]>m200[k] and c[k]>hi and loud
                if name=="contraction": sig=c[k]>m200[k] and any(tight[k-5:k]) and c[k]>hi and loud
                if name=="averages": sig=k in golden
                if name=="reversion": sig=c[k]>m200[k] and min(r2[k-3:k])<10 and c[k]>h[k-1]
                if name=="pullback": sig=c[k]>m200[k]<m50[k] and any(l[q]<=1.01*max(m20[q],m50[q]) for q in range(k-4,k+1)) and r14[k]>40 and min(r14[k-5:k])<=40 and c[k]>h[k-1]
            if not sig: k+=1; continue
            buy=o[k+1]; stop=min(l[k-9:k+1]) if name=="pullback" else buy-2*atr[k]
            if stop>=buy: k+=1; continue
            top=0; line=stop; seen=False; flag=False; sell=None
            for j in range(k+1,n):
                if flag: sell=o[j]; break
                if j>k+1 and o[j]<=stop: sell=o[j]; break
                if l[j]<=stop: sell=stop; break
                top=max(top,c[j])
                if name in("breakout","contraction","averages"):
                    line=max(line,top-3*atr[j]); flag=c[j]<line
                if name=="averages" and m50[j]<=m200[j]: flag=True
                if name=="reversion": flag=r2[j]>70 or c[j]>=m20[j]
                if name=="pullback": seen|=c[j]>m50[j]; flag=(seen and c[j]<m50[j]) or c[j]<m200[j]
            slip=.0005 if sell is not None else 0
            if sell is None: sell=c[-1]
            got=100000/(buy*1.0005)*sell*(1-slip); mine[name].append((sym,ds[k],round((got-100000-fee(100000,got))/1000,6)))
            k=j
names=[r["symbol"] for r in csv.DictReader(open("/data/instruments.csv")) if r["kind"]=="stock" and r["is_active"]=="t"]
study=defaultdict(list)
rows=csv.reader(open("/data/six-trades.csv")); head=next(rows)
for r in rows:  # the first column is the strategy
    x=dict(zip(head[2:],r[2:]))
    if names[int(x["a"])] in W: study[r[0]].append((names[int(x["a"])],days[int(x["t"])],round(float(x["net"])*100,6)))
for q in mine:
    a,b=set(mine[q]),set(study[q]); far=max((abs(x[2]-y[2]) for x,y in zip(sorted(a),sorted(b))),default=0)
    print(q,"plain loops",len(a),"study",len(b),"same signals",{x[:2] for x in a}=={x[:2] for x in b},"largest difference in %",far, sorted({x[:2] for x in a}^{x[:2] for x in b})[:4])
