# plain loops over the raw file: opening-range trades of part one, and flag trades held 5 sessions of part two
import csv
from collections import defaultdict
ids={r["i"]:r["symbol"] for r in csv.DictReader(open("/data/instruments.csv")) if r["symbol"] in("RELIANCE","TATASTEEL","INFY","NIFTY 100")}
B=defaultdict(lambda: defaultdict(dict))
for line in open("/data/bars.csv"):
    p=line.rstrip().split(",")
    if p[0] in ids: B[ids[p[0]]][p[1]][int(p[2])]=tuple(map(float,p[3:]))
full=sorted(d for d,x in B["NIFTY 100"].items() if sum(k<24 for k in x)==24)
def fee(b,s): f=min(20,b*.0003)+min(20,s*.0003); e=(b+s)*.0000317; return f+s*.00025+b*.00003+e+.18*(f+e)
def fee2(b,s): return b*(.00115+.0000317*1.18)+s*(.001+.0000317*1.18)+15.34
for sym in ("RELIANCE","TATASTEEL","INFY"):
    X=B[sym]; days=[d for d in full if all(k in X.get(d,{}) for k in range(24))]; res=[];tg=st=0; res2=[]
    for n,d in enumerate(full):
        if d not in days: continue
        x=X[d]
        if d<"2026":
            hist=full[max(0,n-20):n]
            hh=max(x[0][1],x[1][1])
            for k in range(2,21):
                past=[X[q][k][4] for q in hist if q in days]
                if len(past)>=16 and x[k][3]>hh and x[k][4]>=1.5*sum(past)/len(past): break
            else: k=None
            if k:
                e=x[k+1][0]*1.0005; lo,hi=e*.995,e*1.0075; out=None
                for j in range(k+1,24):
                    o,h,l,c,_=x[j]
                    if j>k+1 and o<=lo: out=o*.9995; st+=1; break
                    if j>k+1 and o>=hi: out=o; tg+=1; break
                    if l<=lo: out=lo*.9995; st+=1; break
                    if h>hi: out=hi; tg+=1; break
                if out is None: out=x[23][3]*.9995
                s=100000*out/e; res.append((s-100000-fee(100000,s))/1000)
        if d<"2026" and n+5<=len(full):
            for k in range(8,21):
                a,b=x[k-4][3],x[k-8][3]
                if a/b-1>=.01 and min(x[k-q][2] for q in(1,2,3))>=a-.5*(a-b) and sum(x[k-q][4] for q in(1,2,3))/3<sum(x[k-q][4] for q in(4,5,6,7))/4 and x[k][3]>max(x[k-q][1] for q in(1,2,3)): break
            else: continue
            path=[(q,j) for q in full[n:n+5] for j in range(24) if q>d or j>k]
            e=x[k+1][0]*1.0005; lo,hi=e*.98,e*1.01; out=None; bad=False
            for m,(q,j) in enumerate(path):
                if q not in days: bad=True; break
                o,h,l,c,_=X[q][j]
                if m and o<=lo: out=o*.9995; break
                if m and o>=hi: out=o; break
                if l<=lo: out=lo*.9995; break
                if h>hi: out=hi; break
            if bad: continue
            if out is None: out=c*.9995
            s=100000*out/e; res2.append((s-100000-fee2(100000,s))/1000)
    print(sym,len(res),round(sum(res)/len(res),4),"targets",tg,"stops",st,"| flag",len(res2),round(sum(res2)/max(1,len(res2)),4))
