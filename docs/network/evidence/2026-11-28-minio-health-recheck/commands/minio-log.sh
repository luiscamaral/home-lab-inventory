export SUDO_ASKPASS=$HOME/.config/bin/answer
echo "now=$(date -u +%FT%TZ)"
echo "minio-1 container: $(docker inspect minio-minio-1 --format 'started={{.State.StartedAt}} restarts={{.RestartCount}} health={{.State.Health.Status}} image={{.Config.Image}}')"
LP=$(docker inspect minio-minio-1 --format '{{.LogPath}}')
echo "log size: $(sudo -A stat -c %s "$LP" | awk '{printf "%.0f MB", $1/1048576}')"
sudo -A tail -c 250000000 "$LP" > $HOME/m1.json
python3 - <<'PY'
import json,re,os,collections,datetime as dt
h=os.path.expanduser("~")
off=[];on=[];dur=collections.Counter();first=last=None;other=collections.Counter()
for line in open(h+"/m1.json",errors="replace"):
    try: d=json.loads(line)
    except Exception: continue
    t=d.get("log",""); ts=d.get("time","")[:19]
    if not ts: continue
    first=first or ts; last=ts
    m=re.search(r"taking drive /data offline: unable to write\+read for ([0-9.]+)s",t)
    if m: off.append(ts); dur[m.group(1)[:4]]+=1
    elif "bringing drive" in t: on.append(ts)
    elif "drive is faulty" in t: other["drive is faulty"]+=1
print("log range:",first,"->",last)
print("drive-offline events:",len(off)," back-online events:",len(on)," 'drive is faulty' lines:",other["drive is faulty"])
print("probe stall length seen (s: count):",dict(dur))
days=collections.Counter(t[:10] for t in off)
print("offline events per UTC day:",dict(sorted(days.items())))
now=dt.datetime.utcnow()
def within(ts,h): return (now-dt.datetime.strptime(ts,"%Y-%m-%dT%H:%M:%S")).total_seconds()<=h*3600
print("offline events last 1h / 6h / 24h / 72h:",*(sum(1 for t in off if within(t,h)) for h in (1,6,24,72)))
print("last 5 offline events:",off[-5:])
PY
rm -f $HOME/m1.json
echo "thanos-store 'syncing blocks failed': 1h=$(docker logs --since 1h thanos-store-thanos-store-gw-1 2>&1 | grep -c 'syncing blocks failed') 24h=$(docker logs --since 24h thanos-store-thanos-store-gw-1 2>&1 | grep -c 'syncing blocks failed')"
