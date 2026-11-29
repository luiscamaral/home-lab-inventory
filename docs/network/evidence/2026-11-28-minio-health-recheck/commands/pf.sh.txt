echo "host=$(hostname) now=$(date -u +%FT%TZ) uptime=$(uptime | sed 's/.*up //;s/,  *[0-9]* user.*//')"
for ip in 192.168.2.50 192.168.0.50 192.168.1.50 192.168.48.45 192.168.48.46 192.168.48.44; do echo "ping 1500B DF -> $ip: $(ping -c 100 -i 0.2 -s 1472 -D -W 1000 $ip 2>&1 | grep 'packets transmitted' | sed 's/, [0-9]* packets received//')"; done
echo "ix0: $(ifconfig ix0 | grep -E 'status|media:' | tr -s ' \t' ' ' | tr '\n' ';')"
a=$(sysctl -n dev.ix.0.mac_stats.remote_faults); sleep 30; b=$(sysctl -n dev.ix.0.mac_stats.remote_faults)
echo "ix0 remote_faults: $a -> $b over 30s (delta $((b-a)))  crc_errs=$(sysctl -n dev.ix.0.mac_stats.crc_errs) local_faults=$(sysctl -n dev.ix.0.mac_stats.local_faults)"
