# plain loops over the raw files for five patterns in five companies without flagged days; compared with candle-trades.csv
import csv
from collections import defaultdict
flagged={r["i"] for r in csv.DictReader(open("/data/flags.csv"))}
ids={r["i"]:r["symbol"] for r in csv.DictReader(open("/data/instruments.csv")) if r["symbol"] in("TATASTEEL","INFY","SBIN","TCS","AXISBANK","NIFTY 100") and r["i"] not in flagged}
W=[x for x in ids.values() if x!="NIFTY 100"]
B=defaultdict(lambda: defaultdict(dict)); Y=defaultdict(dict)
for line in open("/data/bars.csv"):
    p=line.rstrip().split(",")
    if p[0] in ids and 0<=int(p[2])<24: B[ids[p[0]]][p[1]][int(p[2])]=tuple(map(float,p[3:7]))
for r in csv.DictReader(open("/data/daily.csv")):
    if r["i"] in ids: Y[ids[r["i"]]][r["d"]]=tuple(float(r[x]) for x in "ohlc")
full=sorted(d for d,x in B["NIFTY 100"].items() if len(x)==24); alld=sorted(Y["NIFTY 100"])
avg=lambda x: sum(x)/len(x)
def day_fee(b,s): f=min(20,b*.0003)+min(20,s*.0003); e=(b+s)*.0000317; return f+s*.00025+b*.00003+e+.18*(f+e)
def far_fee(b,s): return b*(.00115+.0000317*1.18)+s*(.001+.0000317*1.18)+15.34
def found(name,x,t):  # x: bars as (o,h,l,c), already turned upside down for bearish patterns
    k={"hammer":1,"engulfing":2,"star":3,"harami":2,"marubozu":1}[name]
    if t<30: return None
    B=lambda q: abs(x[q][3]-x[q][0]); usual=lambda q: avg([B(z) for z in range(q-14,q)])
    long=lambda q: B(q)>usual(q); small=lambda q: B(q)<usual(q)/2
    fell=x[t-k][3]<avg([x[z][3] for z in range(t-k-9,t-k+1)])
    o,h,l,c=x[t]; o1,h1,l1,c1=x[t-1]; size=h-l; r=False
    if name=="hammer": r=fell and size>.8*avg([x[z][1]-x[z][2] for z in range(t-14,t)]) and B(t)<=size/3 and min(o,c)-l>=2*B(t) and h-max(o,c)<=.1*size
    if name=="engulfing": r=fell and c1<o1 and c>o and o<=c1 and c>=o1 and B(t)>B(t-1) and long(t)
    if name=="harami": r=fell and c1<o1 and long(t-1) and c>o and small(t) and o>=c1 and c<=o1
    if name=="marubozu": r=c>o and B(t)>=.9*size and B(t)>1.5*usual(t)
    if name=="star": o2,_,_,c2=x[t-2]; r=fell and c2<o2 and long(t-2) and small(t-1) and c>o and c>(o2+c2)/2
    return min(x[z][2] for z in range(t-k+1,t+1)) if r else None
mine=defaultdict(list)
for sym in W:
    assert all(len(B[sym][d])==24 for d in full) and all(d in Y[sym] for d in alld),sym
    q=[B[sym][d][k] for d in full for k in range(24)]; dy=[Y[sym][d] for d in alld]
    for kind,raw,side in (("15m",q,1),("15m",q,-1),("day",dy,1)):
        x=raw if side>0 else [(-o,-l,-h,-c) for o,h,l,c in raw]
        for name in ("hammer","engulfing","star","harami","marubozu"):
            for t in range(len(x)-1):
                if kind=="15m" and not 1<=t%24<=20: continue
                stop=found(name,x,t)
                if stop is None: continue
                end=t-t%24+23 if kind=="15m" else t+10
                if end>=len(x): continue
                buy=x[t+1][0]; 
                if (buy-stop)/abs(buy)<.001: continue
                goal=buy+2*(buy-stop); out=None
                for j in range(t+1,end+1):
                    o,h,l,c=x[j]
                    if j>t+1 and o<=stop: out=o; break
                    if j>t+1 and o>=goal: out=o; break
                    if l<=stop: out=stop; break
                    if h>goal: out=goal; break
                if out is None: out=x[end][3]
                b,s=abs(buy),abs(out); other=100000/(b*(1+side*.0005))*s*(1-side*.0005); B_,S_=(100000,other) if side>0 else (other,100000)
                mine[kind+str(side),name].append((sym,t,round((S_-B_-(day_fee if kind=="15m" else far_fee)(B_,S_))/1000,3)))
names=[r["symbol"] for r in csv.DictReader(open("/data/instruments.csv")) if r["kind"]=="stock" and r["is_active"]=="t"]
rows=csv.reader(open("/data/candle-trades.csv")); head=next(rows); study=defaultdict(list)
for r in rows:
    x=dict(zip(head[2:],r[2:]))
    if names[int(x["a"])] in W: study[r[0],x["key"]].append((names[int(x["a"])],int(x["t"]),round(float(x["net"])*100,3)))
total=0
for k in mine:
    a,b=mine[k],study[k]; ka,kb={x[:2] for x in a},{x[:2] for x in b}; da,db={x[:2]:x[2] for x in a},{x[:2]:x[2] for x in b}; total+=len(a)
    print(*k,"plain loops",len(a),"study",len(b),"signals that differ",len(ka^kb),"results that differ by over 0.002",sum(abs(da[q]-db[q])>.002 for q in ka&kb))
print(W,total)
