# plain loops over the raw files: trades of the idea (high quality, pullback, 4 ATR, 60 sessions) in every company without a demerger, and holding groups of companies
import csv
from collections import defaultdict
ins=[r for r in csv.DictReader(open("/data/instruments.csv"))]; stocks=[r for r in ins if r["kind"]=="stock" and r["is_active"]=="t"]; name={r["i"]:r["symbol"] for r in ins}
skip={r["i"] for r in csv.DictReader(open("/data/flags.csv")) if r["kind"]=="demerger"}
Y=defaultdict(dict)
for r in csv.DictReader(open("/data/daily.csv")): Y[r["i"]][r["d"]]=(float(r["o"]),float(r["h"]),float(r["l"]),float(r["c"]))
S={(r["i"],r["d"]):(float(r["q"]) if r["q"] else None,float(r["v"]) if r["v"] else None) for r in csv.DictReader(open("/data/scores.csv"))}
days=sorted(Y[next(r["i"] for r in ins if r["symbol"]=="NIFTY 100")]); no={d:k for k,d in enumerate(days)}
avg=lambda x: sum(x)/len(x)
def wild(xs,n):
    out=[];e=None
    for k,x in enumerate(xs): e=x if e is None else e+(x-e)/n; out.append(e if k+1>=2*n else None)
    return out
fee=lambda b,s: b*(.00115+.0000317*1.18)+s*(.001+.0000317*1.18)+15.34
mine={}
for r in stocks:
    i=r["i"]
    if i in skip or any(d not in Y[i] for d in days): continue
    o,h,l,c=zip(*(Y[i][d] for d in days)); n=len(days)
    atr=wild([h[0]-l[0]]+[max(h[k]-l[k],abs(h[k]-c[k-1]),abs(l[k]-c[k-1])) for k in range(1,n)],14)
    u=wild([max(c[k]-c[k-1],0) for k in range(1,n)],14); w=wild([max(c[k-1]-c[k],0) for k in range(1,n)],14); r14=[None]+[None if a is None else 100*a/(a+b) for a,b in zip(u,w)]
    m=lambda p,k: avg(c[k-p+1:k+1])
    sig=[False]*n
    for k in range(200,n): sig[k]=c[k]>m(200,k)<m(50,k) and any(l[q]<=1.01*max(m(20,q),m(50,q)) for q in range(k-4,k+1)) and r14[k]>40 and min(r14[k-5:k])<=40 and c[k]>h[k-1]
    free=0
    for k in range(no["2024-11-08"],n):
        if not(sig[k] and not sig[k-1] and k>=free and (S.get((i,days[k]),(None,))[0] or 0)>=70) or k+61>=n: continue
        buy=o[k+1]; stop=buy-4*atr[k]; j=k+1; sell=None
        while j<k+61:
            if j>k+1 and o[j]<=stop: sell=o[j]; break
            if l[j]<=stop: sell=stop; break
            j+=1
        if sell is None: sell=o[j]
        got=100000/(buy*1.0005)*sell*.9995; mine[r["symbol"],days[k]]=(got-100000-fee(100000,got))/1000; free=j
study={(stocks[int(x["a"])]["symbol"],days[int(x["t"])]):float(x["net"])*100 for x in csv.DictReader(open("/data/longer-trades.csv"))}
used={r["symbol"] for r in stocks if r["i"] not in skip and all(d in Y[r["i"]] for d in days)}; study={k:v for k,v in study.items() if k[0] in used}
print("companies",len(used),"trades: plain loops",len(mine),"study",len(study),"same trades",mine.keys()==study.keys(),"largest difference",max(abs(mine[k]-study[k]) for k in mine.keys()&study.keys()),"average",round(avg(list(mine.values())),3),sorted(mine.keys()^study.keys())[:5])
# holding groups: month by month from open to open, before costs
start=no["2024-12-02"]; opens=[k for k in range(start,len(days)) if days[k][:7]!=days[k-1][:7]]+[None]
for g,ok in (("all",lambda q,v:True),("high",lambda q,v:q is not None and q>=70),("fair",lambda q,v:q is not None and v is not None and q>=70 and v>=55)):
    x=1
    for a,b in zip(opens,opens[1:]):
        p=[]
        for r in stocks:
            i=r["i"]; d=days[a]
            if d not in Y[i] or not ok(*S.get((i,days[a-1]),(None,None))): continue
            if any(days[a]<f<=(days[b] if b else days[-1]) for f in [q["d"] for q in csv.DictReader(open("/data/flags.csv")) if q["i"]==i and q["kind"]=="demerger"]): continue
            p.append((Y[i][days[b]][0] if b else Y[i][days[-1]][3])/Y[i][d][0])
        x*=avg(p)
    print("holding",g,"before costs",round((x-1)*100,1))
