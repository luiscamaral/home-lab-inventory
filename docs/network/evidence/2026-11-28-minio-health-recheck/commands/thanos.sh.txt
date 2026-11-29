echo "now=$(date -u +%FT%TZ) host=$(hostname)"
for c in $(docker ps --format '{{.Names}}' | grep -E 'thanos-(sidecar|store|compact|rule|query)'); do
  e=$(docker logs --since 6h $c 2>&1 | sed 's/\x1b\[[0-9;]*m//g' | grep -c -E 'level=(error|warn)')
  echo "== $c status=$(docker inspect $c --format '{{.State.Health.Status}} restarts={{.RestartCount}}') warn+error lines last 6h=$e"
  docker logs --since 6h $c 2>&1 | sed 's/\x1b\[[0-9;]*m//g' | grep -E 'level=(error|warn)' | sed -E 's/ts=[^ ]+ //; s/[0-9]{4,}/N/g' | cut -c1-210 | sort | uniq -c | sort -rn | head -3
done
