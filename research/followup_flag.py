import sys; sys.argv=["x","learn","/data"]; sys.path.insert(0,"/r")
import numpy as np, intraday_study as S
ins,stocks,days,row,id_of,g=S.load(); P,U,X,pr=S.build(stocks,days,row,id_of,g); o,h,l,c=pr
years=np.array([int(d[:4]) for d in days]); month=np.array([int(d[:4])*12+int(d[5:7]) for d in days]); month-=month.min()
n,D,K=c.shape; per={"23-24":(2023,2024),"25":(2025,),"26":(2026,)}
def ahead(H):
    "from the next bar's open to 15:15 on the H-th session (1 = same day); demerger days are blank and drop out"
    r=np.full(c.shape,np.nan); e=np.full((n,D),np.nan); e[:, :D-H+1]=c[:,H-1:,23]
    r[:,:,:21]=e[:,:,None]/o[:,:,1:22]-1; r[:,:,0]=np.nan
    return np.where(np.abs(r)<.6,r,np.nan)
def t_of(x,m):
    ok=~np.isnan(x); x,m=x[ok],m[ok]; s=np.bincount(m,weights=x-x.mean()); u=np.unique(m); return x.mean()*100,x.mean()/(np.sqrt((s[u]**2).sum()*len(u)/(len(u)-1))/len(x)),len(x)
for key in ("flag","squeeze","gap_up","leader","opening_range"):
    s=S.first_only(P[key]); a,d,k=np.where(s); print("==",key)
    for H in (1,2,3,5,10,20):
        r=ahead(H); 
        with np.errstate(all="ignore"):
            same=np.nanmean(r,axis=0)              # all companies, same moment
            rel=r-same[None]
            own=np.stack([np.nanmean(np.where(np.isin(years,y)[None,:,None],rel,np.nan),axis=(1,2)) for y in ((2023,2024),(2025,),(2026,))])  # each company's usual lead that period
        which=np.where(years<=2024,0,years-2024)
        x1,x2,x3=r[a,d,k],rel[a,d,k],rel[a,d,k]-own[which[d],a]
        out=[]
        for y in per.values():
            q=np.isin(years[d],y); out.append(" ".join(f"{v[0]:+.2f}(t{v[1]:+.1f})" for v in (t_of(z[q],month[d[q]]) for z in (x1,x2,x3))))
        print(f"  {H:2} sessions | raw, vs all then, vs own usual | "+" | ".join(out)+f" | n {len(a)}")
s=S.first_only(P["flag"]); a,d,k=np.where(s); r=ahead(5); same=np.nanmean(r,axis=0); rel=(r-same[None])[a,d,k]
cnt=np.bincount(a,minlength=n); tot=np.array([np.nansum(rel[a==i]) for i in range(n)])*100; order=np.argsort(-tot)
print("most signals",[(stocks.symbol[i],int(cnt[i])) for i in np.argsort(-cnt)[:8]]); print("best",[(stocks.symbol[i],round(tot[i],0)) for i in order[:6]],"total",round(tot.sum(),0),"companies ahead",int((tot>0).sum()),"of",int((cnt>0).sum()))
top=set(order[:5]); q=np.array([i not in top for i in a]); print("without best 5:",t_of(rel[q],month[d[q]]))
print("by month ahead",sum(np.nanmean(rel[month[d]==m])>0 for m in np.unique(month[d])),"of",len(np.unique(month[d])))
