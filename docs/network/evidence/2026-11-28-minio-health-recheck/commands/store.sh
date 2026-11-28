echo "now=$(date -u +%FT%TZ)"
c=thanos-store-thanos-store-gw-1
docker inspect $c --format 'created={{.Created}} started={{.State.StartedAt}} finished={{.State.FinishedAt}} exit={{.State.ExitCode}} oom={{.State.OOMKilled}} restarts={{.RestartCount}} policy={{.HostConfig.RestartPolicy.Name}} health={{.State.Health.Status}}'
docker inspect $c --format 'image={{.Config.Image}} cmd={{json .Config.Cmd}}' | cut -c1-260
echo "-- last 12 log lines:"; docker logs --tail 12 $c 2>&1 | sed 's/\x1b\[[0-9;]*m//g' | sed -E 's/ts=[^ ]+ //' | cut -c1-210
echo "-- store runs: $(docker ps --filter name=$c --format '{{.Status}}')"
