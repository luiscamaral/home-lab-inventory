H=$HOME
echo "host=$(hostname) now=$(date -u +%FT%TZ) uptime=$(uptime -p 2>/dev/null)"
for i in eth0 eth4 eth4.10 bond0 bond0.10; do [ -d /sys/class/net/$i ] && echo "$i mtu=$(cat /sys/class/net/$i/mtu) speed=$(cat /sys/class/net/$i/speed 2>/dev/null) oper=$(cat /sys/class/net/$i/operstate) carrier_changes=$(cat /sys/class/net/$i/carrier_changes 2>/dev/null) rx_err=$(cat /sys/class/net/$i/statistics/rx_errors) rx_crc=$(cat /sys/class/net/$i/statistics/rx_crc_errors 2>/dev/null) rx_drop=$(cat /sys/class/net/$i/statistics/rx_dropped) tx_err=$(cat /sys/class/net/$i/statistics/tx_errors) tx_drop=$(cat /sys/class/net/$i/statistics/tx_dropped)"; done
echo "ethtool eth4: $(ethtool eth4 2>/dev/null | grep -E 'Speed|Duplex|Link detected|Auto-negotiation|partner advertised auto' | tr -s ' \t' ' ' | tr '\n' ';')"
P=/volume2/servers/dockermaster/docker/MinIO/minio-data/thanos/01KSNS7SHMJME9FYMC8D1Q1WNS/index/fbb40eab-4ded-458a-9373-eeefe529807a/part.1
[ -r "$P" ] || P=$(ls /volume2/servers/dockermaster/docker/MinIO/minio-data/thanos/*/index/*/part.1 2>/dev/null | head -1)
tn(){ python3 -c 'import time;print(time.time())'; }
s=$(tn); out=$(dd if="$P" of=/dev/null bs=1M count=4 iflag=direct 2>&1 | tail -1); e=$(tn)
echo "LOCAL control, same file, 4MiB direct read: elapsed_s=$(awk -v s=$s -v e=$e 'BEGIN{printf "%.2f",e-s}') result=[$out]"
echo "load: $(cut -d' ' -f1-3 /proc/loadavg)  vol2: $(df -h /volume2 | tail -1 | awk '{print $3"/"$2" ("$5")"}')"
