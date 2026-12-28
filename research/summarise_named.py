# writes backend/seed/named_strategies.json for the app from the report of named_strategies.py
import json
r=json.load(open("/data/named.json"))
def side(x): return {"trades":x["trades"],**{k:round(x[k],3) for k in("before","after","excess","win","loss") if k in x},**({"won":round(x["won"],1),"bars":round(x["bars"],1)} if "won" in x else {})}
rows=[{"key":x["key"],"family":x["family"],"name":x["name"],"leaves":x["leaves"],"same_day":x["same_day"],"daily":x["bars"]=="day","passes":x["passes"],"all":side(x["all"]),"years":[side(v) for v in x["periods"].values()],
  "supports":[{"name":n,"with":side(x["supports"][k]["with"]),"without":side(x["supports"][k]["without"])} for k,n in (("heavy","Volume at least 1.5 times the usual"),("market","Nifty 100 moving the same way"),("trend","50-day trend the same way"),("oi","Open interest building the same way"))],
  "every_support":side(x["every_support"]),"lengths":[{"pair":k,**side(v)} for k,v in x.get("lengths",{}).items()]} for x in r["rows"]]
json.dump({"until":r["until"],"periods":["2023-24","2025","2026"],"charges":{k:round(v,3) for k,v in r["charges"].items()},"slip":r["slip"],"rows":rows},open("/seed/named_strategies.json","w"),indent=1)
