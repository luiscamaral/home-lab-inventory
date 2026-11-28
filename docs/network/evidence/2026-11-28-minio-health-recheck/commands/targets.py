import json, urllib.request
P="http://192.168.59.19:9090"
d=json.load(urllib.request.urlopen(P+"/api/v1/targets?state=active",timeout=60))["data"]["activeTargets"]
print("active targets:", len(d), "| down:", sum(1 for t in d if t["health"]!="up"))
for t in d:
    if t["health"]!="up":
        print(" ", t["labels"].get("job"), t["labels"].get("instance"), "| scrapeUrl:", t["scrapeUrl"], "| since lastScrape:", t["lastScrape"][:19], "| duration:", round(t.get("lastScrapeDuration",0),2), "s | error:", (t["lastError"] or "")[:150])
