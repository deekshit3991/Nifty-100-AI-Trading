# writes backend/seed/candles.json for the app from the report of candles.py
import json
r=json.load(open("/data/candles.json")); Q=("learn","choose","check")
def side(x): return {"trades":x["trades"],**{k:round(x[k],3) for k in("before","after","excess","win","loss","risk") if k in x},**{k:round(x[k],1) for k in("won","target","stop","bars") if k in x}}
out={"until":r["until"],"periods":["2023-24","2025","2026"],"charges":{k:round(v,3) for k,v in r["charges"].items()},"slip":r["slip"],
 "rows":[{"key":x["key"],"daily":x["kind"]=="day","short":x["side"]<0,"name":x["name"],"passes":x["passes"],"all":side(x["all"]),"years":[side(x["periods"][q]) for q in Q],"confirmed":side(x["confirmed"]),"exits":[{"name":e["name"],**side(e)} for e in x["exits"]]} for x in r["rows"]],
 "groups":[{"daily":g["kind"]=="day","short":g["side"]<0,"all":side(g["all"]),"random":side(g["random"]),"confirmed":side(g["confirmed"]),"four":side(g["four"]),"supports":[{"name":s["name"],"with":side(s["with"]),"without":side(s["without"])} for s in g["supports"]]} for g in r["groups"]],
 "warnings":[{"name":w["name"],"signals":w["signals"],"move":round(w["10"]["move"],2),"years":[round(v,2) for v in w["10"]["years"]]} for w in r["warnings"]]}
json.dump(out,open("/seed/candles.json","w"),indent=1)
