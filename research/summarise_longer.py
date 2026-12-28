# writes backend/seed/longer.json for the app from the report of longer.py
import csv,json
r=json.load(open("/data/longer.json")); GOOD=("quality","idea","grid")
def side(x,good=True): return {"trades":x["trades"],**{k:round(x[k],2) for k in("before","after","lead","win","loss",*(["lead_good"] if good else [])) if k in x},**{k:round(x[k],1) for k in("won","stopped") if k in x},**({"t":round(x["t_lead"],1)} if x.get("t_lead") is not None else {})}
curve=lambda x:{"a_year":round(x["a_year"],1),"total":round(x["total"],1),"fall":round(x["fall"],1),"years":[{"year":y["year"],"return":round(y["return"],1)} for y in x["years"]]}
nifty=next(q["i"] for q in csv.DictReader(open("/data/instruments.csv")) if q["symbol"]=="NIFTY 100")
c={q["d"]:float(q["c"]) for q in csv.DictReader(open("/data/daily.csv")) if q["i"]==nifty}; days=sorted(c); line=[c[days[days.index(r["holding_start"])-1]]]+[c[d] for d in days if d>=r["holding_start"]]
top=line[0]; fall=0; base=line[0]; years=[]
for d,v in zip([d for d in days if d>=r["holding_start"]],line[1:]):
    top=max(top,v); fall=min(fall,v/top-1)
for y in ("2024","2025","2026"):
    e=c[max(d for d in days if d.startswith(y))]; years.append({"year":int(y),"return":(e/base-1)*100}); base=e
index=curve({"total":(line[-1]/line[0]-1)*100,"a_year":((line[-1]/line[0])**(252/(len(line)-1))-1)*100,"fall":fall*100,"years":years})
grid=[{"buy":x["buy"],"sessions":x["sessions"],"stop":x["stop"],**side(x),"parts":[side(x["early"]),side(x["late"])]} for x in r["grid"]]
out={"until":r["until"],"first":r["first"],"scored":r["scored"],"cost":round(r["cost"],2),"holds":[{"sessions":x["sessions"],"cost_a_year":round(x["cost_a_year"],1),**side(x,False)} for x in r["holds"]],"stops":[{"stop":x["stop"],**side(x,False)} for x in r["stops"]],
 "quality":[{"group":x["group"],**side(x),"parts":[side(x["early"]),side(x["late"])]} for x in r["quality"]],"idea":{"passes":r["idea"]["passes"],**side(r["idea"]),"parts":[side(r["idea"]["early"]),side(r["idea"]["late"])]},"grid":grid,
 "start":r["holding_start"],"holding":[{"group":x["group"],"companies":x["companies"],"turnover":round(x["turnover"],2),**curve(x)} for x in r["holding"]],"index":index,"account":{**curve(r["account"]),"invested":round(r["account"]["invested"]),"trades":r["account"]["trades"]}}
json.dump(out,open("/seed/longer.json","w"),indent=1)
print(index); print("ahead of holding all in both periods:",[(x["buy"],x["sessions"],x["stop"],x["lead"],x.get("t")) for x in grid if all(p["lead"]>0 for p in x["parts"])],"after costs too",sum(all(p["lead"]>0 and p["after"]>0 for p in x["parts"]) for x in grid))
