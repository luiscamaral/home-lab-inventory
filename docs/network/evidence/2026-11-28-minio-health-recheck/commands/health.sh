echo "host=$(hostname) now=$(date -u +%FT%TZ) uptime=$(uptime -p)"
echo "containers running/all: $(docker ps -q | wc -l)/$(docker ps -aq | wc -l)"
echo "unhealthy: $(docker ps --format '{{.Status}}' | grep -c unhealthy)  restarting: $(docker ps --format '{{.Status}}' | grep -c Restarting)"
echo "-- containers not healthy, restarting, or exited:"
docker ps -a --format '{{.Names}}|{{.Status}}' | grep -E 'unhealthy|Restarting|Exited|Created|Dead' | head -12
echo "-- disk /: $(df -h / | tail -1 | awk '{print $3"/"$2" ("$5")"}')"
echo "-- NFS mounts (device mountpoint options):"
grep ' nfs' /proc/mounts | awk '{print $1, $2}' 
grep ' /nfs/dockermaster ' /proc/mounts | grep -o -E 'vers=[0-9.]+|hard|soft|proto=[a-z]+|timeo=[0-9]+|retrans=[0-9]+|nconnect=[0-9]+|addr=[0-9.]+' | tr '\n' ' '; echo
echo "tnas resolves to: $(getent hosts tnas | awk '{print $1}')"
echo "-- systemd: $(timeout 15 systemctl is-system-running 2>&1)"; systemctl --failed --no-legend 2>/dev/null | head -5
echo "-- docker daemon.json:"; cat /etc/docker/daemon.json 2>/dev/null | tr -d '\n' | cut -c1-300; echo
