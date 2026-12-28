import json
a,b,o=(json.load(open(f"/data/{f}.json")) for f in ("report-check","report2-check","oi-result"))
Q=("learn","choose","check")
def side(r,e=None,get=None):
    x=[get(q) for q in Q]; n=sum(v["trades"] for v in x); w=lambda k:round(sum(v[k]*v["trades"] for v in x)/n,3)
    return {"trades":n,"before":w("before_costs"),"after":w("average"),"won":round(w("won"),1),"target":round(w("target"),1),"stop":round(w("stop"),1),"years":[round(v["average"],3) for v in x]}
pb={p["key"]:p for p in b["patterns"]}
out={"until":a["until"],"periods":["2023-24","2025","2026"],"stocks":100,
 "day":{"charges":round(a["cost"],3),"pair":a["main"],"any":side(a,get=lambda q:a["any_time"][a["main"]][q])},
 "days":{"charges":round(b["cost"],3),"pair":b["main"],"any":side(b,get=lambda q:b["any_time"][b["main"]][q])},"slip":a["slip"],
 "patterns":[{"name":p["name"],"passes":p["passes"] or pb[p["key"]]["passes"],"day":side(a,get=lambda q:p["results"][a["main"]][q]),"days":side(b,get=lambda q:pb[p["key"]]["results"][b["main"]][q]),
   "pairs":[{"pair":e,"hold":h,**side(None,get=lambda q:r["results"][e][q])} for h,r,es in (("Same day",p,a["exits"]),("Up to 5 sessions",pb[p["key"]],b["exits"])) for e in es]} for p in a["patterns"]],
 "supports":[{"name":s["name"],"with":side(a,get=lambda q:s["with"][q]),"without":side(a,get=lambda q:s["without"][q])} for s in a["supports"]],
 "all":side(a,get=lambda q:a["all_patterns"][q]),
 "often":side(b,get=lambda q:b["any_time"]["0.5/2"][q]),
 "models":[{"hold":h,"pair":m["exit"],"kind":m["model"],"inputs":r["inputs"],"y2025":{k:round(m["choose"][k],3) for k in("trades","average","before_costs","won")},"y2026":{k:round(m["check"][k],3) for k in("trades","average","before_costs","won")}} for h,r in(("Same day",a),("Up to 5 sessions",b)) for m in [r["models"][r["best"]]]],
 "oi":{"sessions":o["sessions"],"rows":[{"name":x["name"],"trades":x["trades"],"before":round(x["before_costs"],3),"after":round(x["average"],3)} for x in o["rows"][1:4]]},"night":round(b["night"],3),"inside":round(b["inside"],3)}
s=lambda x:x
all_all=a["support_count"][7]; out["every_support"]=side(a,get=lambda q:all_all[q])
json.dump(out,open("/seed/intraday_study.json","w"),indent=1); print(json.dumps({k:out[k] for k in("day","days","often","all","every_support","models","night","inside","oi")},indent=0)[:3500])
