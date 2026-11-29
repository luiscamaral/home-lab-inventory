echo "now=$(date -u +%FT%TZ)"
for c in grafana-grafana-1 zot-meta-backup; do
  echo "== $c: $(docker inspect $c --format 'started={{.State.StartedAt}} restarts={{.RestartCount}} health={{.State.Health.Status}} failing_streak={{.State.Health.FailingStreak}}')"
  echo "   healthcheck: $(docker inspect $c --format '{{json .Config.Healthcheck.Test}}' | cut -c1-160)"
  docker inspect $c --format '{{range .State.Health.Log}}{{.End}} exit={{.ExitCode}} {{println .Output}}{{end}}' | tail -6 | cut -c1-200
done
echo "-- grafana log (errors, last 30 min):"; docker logs --since 30m grafana-grafana-1 2>&1 | grep -i -E 'level=error|database is locked|sqlite|disk|timeout' | tail -5 | cut -c1-220
