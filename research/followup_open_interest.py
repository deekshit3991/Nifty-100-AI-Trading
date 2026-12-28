import sys,json; sys.argv=["x","learn","/data"]; sys.path.insert(0,"/r")
import numpy as np, pandas as pd, intraday_study as S
ins,stocks,days,row,id_of,g=S.load(); P,U,X,pr=S.build(stocks,days,row,id_of,g); n,D,K=pr[3].shape
t=pd.read_csv("/data/oi15.csv",names=["i","e","t","c","v","oi"]); t["d"]=t.t.str[:10]; t["k"]=(t.t.str[11:13].astype(int)*60+t.t.str[14:16].astype(int)-555)//15
no={d:q for q,d in enumerate(days)}; t=t[t.d.isin(no)&t.i.isin(row)&t.k.between(0,24)&(t.d>="2026-11-25")]
q=t.groupby(["i","d","k"]).agg(oi=("oi","sum"),m=("e","nunique")).reset_index(); q=q[q.m==3]
oi=np.full((n,D,25),np.nan); oi[q.i.map(row),q.d.map(no),q.k]=q.oi
last=pd.DataFrame(oi.reshape(n,-1).T).ffill(limit=2).to_numpy().T.reshape(n,D,25); prev=np.full((n,D),np.nan); prev[:,1:]=np.nanmax(np.stack([last[:,:-1,24],np.where(np.isnan(last[:,:-1,24]),last[:,:-1,23],np.nan)]),axis=0)
ch=last[:,:,:24]/prev[:,:,None]-1; hour=np.full_like(ch,np.nan); hour[:,:,4:]=last[:,:,4:24]/last[:,:,:20]-1
use=~np.isnan(ch); print("sessions",int(use.any(axis=(0,2)).sum()),"companies",int(use.any(axis=(1,2)).sum()),"typical |change|",np.nanpercentile(np.abs(ch),[50,90]))
every=np.zeros((n,D,K),bool); every[:,:,1:21]=True
union=np.logical_or.reduce([S.first_only(p) for p in P.values()]); up=X["move"]>0; years=np.ones(D,int); out=[]
o1=S.outcomes(pr,*S.EXITS["0.75/0.5"]); o2=S.outcomes(pr,*S.EXITS["1/1"])
for name,m in (("any time",every&use),("a pattern",union&use),("pattern, OI up 1%+ today, price up",union&use&up&(ch>.01)),("pattern, OI up 3%+ today, price up",union&use&up&(ch>.03)),("pattern, OI up 1%+ in the last hour, price up",union&use&up&(hour>.01)),
   ("pattern, OI down 1%+ today, price up",union&use&up&(ch<-.01)),("any time, OI up 3%+, price up",every&use&up&(ch>.03)),("pattern, OI up 1%+ and all: market, sector up, heavy volume",union&use&up&(ch>.01)&U["market_up"]&U["sector_up"]&U["very_heavy"])):
    r=S.describe(m,o1,years,1); r2=S.describe(m,o2,years,1); print(f"{name:62}",{k:round(v,3) for k,v in r.items() if k in("trades","average","before_costs","t")},"1/1 before",round(r2.get("before_costs",9),3)); out.append({"name":name,**r})
json.dump({"sessions":int(use.any(axis=(0,2)).sum()),"rows":out},open("/data/oi-result.json","w"))
