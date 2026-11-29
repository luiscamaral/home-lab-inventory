echo "now=$(date -u +%FT%TZ)"
c=grafana-grafana-1
docker inspect $c --format 'status={{.State.Status}} health={{.State.Health.Status}} streak={{.State.Health.FailingStreak}} started={{.State.StartedAt}}'
docker inspect $c --format 'data volume: {{range .Mounts}}{{if eq .Destination "/var/lib/grafana"}}{{.Source}}{{end}}{{end}}'
P=$(docker inspect -f '{{.State.Pid}}' $c)
echo "grafana pid=$P  process states (count by state):"; ps -eo pid,stat,comm --no-headers | awk -v p=$P 'BEGIN{}{print}' | grep -E " grafana" | awk '{print $2}' | sort | uniq -c | tr '\n' ' '; echo
echo "threads in D state under grafana: $(ls /proc/$P/task 2>/dev/null | while read t; do awk '{print $3}' /proc/$P/task/$t/stat 2>/dev/null; done | grep -c D)"
echo "container cpu/mem: $(docker stats --no-stream --format '{{.CPUPerc}} cpu, {{.MemUsage}}' $c 2>/dev/null)"
F=/nfs/dockermaster/docker/grafana/data/grafana.db
echo "grafana.db: $(ls -l $F 2>&1 | awk '{print $5" bytes"}')"
tn(){ python3 -c 'import time;print(time.time())'; }
s=$(tn); timeout 60 dd if=$F of=/dev/null bs=4k iflag=direct count=20 2>/dev/null; rc=$?; e=$(tn); echo "NFS 4KB direct reads of grafana.db x20: rc=$rc avg_ms=$(awk -v s=$s -v e=$e 'BEGIN{printf "%.0f",(e-s)*1000/20}')"
echo "wal/journal files: $(ls /nfs/dockermaster/docker/grafana/data | grep -E 'grafana.db-(wal|shm|journal)' | tr '\n' ' ')"
echo "-- grafana log, last 6 lines (shortened):"; docker logs --tail 6 $c 2>&1 | sed 's/\x1b\[[0-9;]*m//g' | cut -c1-200
