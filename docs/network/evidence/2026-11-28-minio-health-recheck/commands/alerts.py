import json, urllib.request, urllib.parse, datetime as dt
P="http://192.168.59.19:9090"; AM="http://192.168.59.27:9093"
def get(base, path, **q):
    u=base+path+("?"+urllib.parse.urlencode(q) if q else "")
    with urllib.request.urlopen(u, timeout=60) as r: return json.load(r)
print("now:", dt.datetime.now(dt.timezone.utc).strftime("%FT%TZ"))
al=get(AM,"/api/v2/alerts", active="true", silenced="false", inhibited="false")
print("firing alerts:", len(al))
for a in sorted(al, key=lambda x:(x["labels"].get("severity",""), x["startsAt"])):
    print(" ", a["labels"].get("severity","?").ljust(8), a["startsAt"][:16], a["labels"].get("alertname"), "|", (a["annotations"].get("summary") or "")[:95])
def q(e):
    return get(P,"/api/v1/query",query=e)["data"]["result"]
print("\nup==0 targets now:")
for s in q("up == 0"): print(" ", s["metric"].get("job"), s["metric"].get("instance"))
print("\nthanos/minio related:")
for e in ('minio_cluster_drive_offline_total','minio_node_drive_offline_total','minio_cluster_health_drives_offline_count','minio_bucket_replication_pending_count','minio_bucket_replication_failed_count'):
    r=q(e)
    for s in r[:4]: print(" ", e, s["metric"].get("instance") or s["metric"].get("server",""), s["value"][1])
