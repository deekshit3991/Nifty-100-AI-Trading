# plain loops, straight from the database: both paper ideas followed from December 2024 with whole holdings in shares, then compared with app/paper.py
# run: docker compose run --rm --no-deps -T migrate python - < research/check_paper.py
import os, psycopg
from collections import defaultdict
from datetime import date
db=psycopg.connect(os.environ["DATABASE_URL"].replace("+psycopg","")); q=lambda x: db.execute(x).fetchall()
name=dict(q("select id,symbol from instrument where kind='stock' and is_active")); Y=defaultdict(dict)
for i,d,o,h,l,c,v in q("select instrument_id,session_date,open,high,low,close,volume from market_bar where interval='day'"): Y[i][d]=[float(o),float(h),float(l),float(c),float(v)]
n100=q("select id from instrument where symbol='NIFTY 100'")[0][0]; days=sorted(Y[n100])
S={(d,i):(None if a is None else float(a),None if b is None else float(b)) for d,i,a,b in q("select session_date,instrument_id,quality,valuation from stock_score where version=(select max(version) from stock_score)")}
acts=q("select distinct instrument_id,ex_date,subject,price_factor,cash_amount from corporate_action where ex_date<=current_date"); split=defaultdict(float)
paid=defaultdict(float)
for i,d,_,_,cash in acts:
    if cash is None: continue
    x=float(cash)
    for j,e,_,f,_ in acts:
        if j==i and e>d and f is not None: x*=float(f)
    paid[i,d]+=x
part=set(q("select instrument_id,session_date from price_flag where kind='demerger'"))
grow={}  # shares held become this many times more on that day: dividends put back in, and a demerged part kept
for i in name:
    mine=sorted(Y[i])
    for a,d in zip(mine,mine[1:]):
        g=Y[i][a][3]/Y[i][d][0] if (i,d) in part else 1
        cash=sum(x for (j,e),x in paid.items() if j==i and a<e<=d) if any(j==i for j,_ in paid) else 0
        g*=1+cash/Y[i][d][3]
        if g!=1: grow[i,d]=g
B=.001+.00015+.0000307*1.18+.000001*1.18+.0005; E=.001+.0000307*1.18+.000001*1.18+.0005
from app.study import BUY,SELL
print("rates",BUY,SELL,"mine",B,E); B,E=BUY,SELL
start=next(k for k,d in enumerate(days) if d>=date(2024,12,2)); FEE=15.34
def fair(d): return {i for i in name if (S.get((d,i)) or (None,))[0] is not None and S[d,i][1] is not None and S[d,i][0]>=70 and S[d,i][1]>=55 and d in Y[i]}
def every(d): return {i for i in name if d in Y[i]}
def hold(pick):
    cash,own,ends=1e6,{},[]
    last={}
    for k in range(start+1,len(days)):
        d,e=days[k],days[k-1]
        for i in own: own[i]*=grow.get((i,d),1)
        px=lambda i: Y[i][d][0] if d in Y[i] else last[i]
        if k==start+1 or d.month!=e.month:
            want=pick(e)
            for i in [i for i in own if i not in want]: cash+=own.pop(i)*px(i)*(1-E)-FEE
            want={i for i in want if i in own or d in Y[i]}
            fairshare=(cash+sum(u*px(i) for i,u in own.items()))/len(want)
            for i in own:
                if own[i]*px(i)>1.25*fairshare:
                    more=own[i]*px(i)-fairshare; own[i]-=more/px(i); cash+=more*(1-E)-FEE
            need={i:fairshare-own.get(i,0)*px(i) for i in want if d in Y[i]}; need={i:x for i,x in need.items() if x>0}
            cut=min(1,cash/sum(need.values()))
            for i,x in need.items(): own[i]=own.get(i,0)+x*cut/(1+B)/px(i); cash-=x*cut
        for i in name:
            if d in Y[i]: last[i]=Y[i][d][3]
        ends.append(cash+sum(u*last[i] for i,u in own.items()))
    return ends
def signals():
    out=defaultdict(list)
    for i in name:
        ds=sorted(Y[i]); bars=[list(Y[i][d]) for d in ds]
        for k,d in enumerate(ds):
            if (i,d) in part:
                f=bars[k][0]/bars[k-1][3]
                for b in bars[:k]: b[:4]=[x*f for x in b[:4]]
        atr=None; tr=[]; was=False
        for k,b in enumerate(bars):
            tr.append(b[1]-b[2] if k==0 else max(b[1],bars[k-1][3])-min(b[2],bars[k-1][3]))
            if k==13: atr=sum(tr)/14
            if k>13: atr=(atr*13+tr[k])/14
            now=False
            if k>=200:
                m=lambda n: sum(x[3] for x in bars[k-n+1:k+1])/n
                now=b[3]>m(50)>m(200) and all(b[3]>x[1] for x in bars[k-20:k]) and b[4]>1.5*sum(x[4] for x in bars[k-20:k])/20
            sc=(S.get((ds[k],i)) or (None,))[0]
            if now and not was and sc is not None and sc>=70: out[ds[k]].append((-sc,name[i],i,atr/b[3]))
            was=now
    return out
def breakouts():
    sig=signals(); cash,own,done,ends,last=1e6,{},[],[],{}
    for k in range(start+1,len(days)):
        d,e=days[k],days[k-1]
        before={i:p["u"] for i,p in own.items()}  # places are sized on the evening before
        for i,p in own.items():
            g=grow.get((i,d),1); p["u"]*=g
            if (i,d) in part: p["stop"]*=Y[i][d][0]/last[i]
        for i in [i for i,p in own.items() if k-p["k"]>=20 and d in Y[i]]:
            p=own.pop(i); got=p["u"]*Y[i][d][0]*(1-E)-FEE; cash+=got; done.append((name[i],p["d"],d,got/p["paid"]-1,"time"))
        total=cash+sum(before[i]*last[i] for i in own)
        room=10-len(own)
        for _,_,i,a in sorted(x for x in sig.get(e,[]) if x[2] not in own)[:room]:
            put=min(total/10,cash)
            if d not in Y[i] or put<total/20: continue
            o=Y[i][d][0]; cash-=put; own[i]=dict(u=put/(1+B)/o,k=k,d=d,paid=put,stop=o-4*a*last[i]*(Y[i][d][0]/last[i] if (i,d) in part else 1))
        for i in list(own):
            p=own[i]
            if d not in Y[i] or Y[i][d][2]>p["stop"]: continue
            sell=Y[i][d][0] if p["k"]<k and Y[i][d][0]<=p["stop"] else p["stop"]
            del own[i]; got=p["u"]*sell*(1-E)-FEE; cash+=got; done.append((name[i],p["d"],d,got/p["paid"]-1,"stop"))
        for i in name:
            if d in Y[i]: last[i]=Y[i][d][3]
        ends.append(cash+sum(p["u"]*last[i] for i,p in own.items()))
    return ends,done
mine={"quality":hold(fair),"all":hold(every)}; mine["breakouts"],trades=breakouts()
from app import paper as P
from app.core.db import session_scope
from app.strategy import load
with session_scope() as s: p=P.Prices(load(s)); lists=P.index_lists(s)
D={}; r=P.play(p,start,D,lambda t,b: P.decide(p,t,b,lists))
for k,v in mine.items():
    app=[x[k] for x in r.line]; print(k,"days",len(v),len(app),"last value",round(v[-1],2),round(app[-1],2),"largest gap in any day, rupees",round(max(abs(a-b) for a,b in zip(v,app)),4))
theirs={(p.names[x["id"]].symbol,x["since"],x["until"],x["how"]):x["result"]/100 for x in r.books["breakouts"].closed}; own={t[:3]+(t[4],):t[3] for t in trades}
print("trades",len(own),len(theirs),"same",own.keys()==theirs.keys(),"largest difference in result",max(abs(own[k]-theirs[k]) for k in own.keys()&theirs.keys()),sorted(own.keys()^theirs.keys())[:4])
# later data must not change earlier decisions: cut the prices short and decide again
import copy,random
random.seed(4); bad=0; tried=random.sample(range(start,len(days)-1),25)
for t in tried:
    m=copy.copy(p.m); m.sessions=p.days[:t+1]; m.stocks=[]
    for x in p.m.stocks:
        k=sum(1 for d in x.dates if d<=p.days[t]); y=type(x)(x.id,x.symbol,x.name,x.industry,x.dates[:k],x.o[:k],x.h[:k],x.l[:k],x.c[:k],x.v[:k]); y.demergers=[a for a in x.demergers if a[0]<=p.days[t]]; y.dividends=[a for a in x.dividends if a[0]<=p.days[t]]
        m.stocks.append(y.prepare())
    m.__post_init__(); c=P.Prices(m); E2={}; P.play(c,start,E2,lambda t,b: P.decide(c,t,b,lists)); a,b=E2[p.days[t]],D[p.days[t]]
    bad+=[a[k] for k in ("all","fair","passed")]!=[b[k] for k in ("all","fair","passed")] or [(x["id"],round(x["atr"],9)) for x in a["buy"]]!=[(x["id"],round(x["atr"],9)) for x in b["buy"]]
print("evenings decided again without later data",len(tried),"different",bad)
