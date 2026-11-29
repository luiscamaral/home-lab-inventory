H=$HOME
echo "host=$(hostname) now=$(date -u +%FT%TZ)"
for ip in 192.168.2.50 192.168.0.50 192.168.1.50 192.168.48.1; do
  ping -c 100 -i 0.2 -W 1 -s 56 $ip > $H/e_s_$ip.txt 2>&1 &
  ping -c 100 -i 0.2 -W 1 -M do -s 1472 $ip > $H/e_l_$ip.txt 2>&1 &
done
wait
printf "%-14s %-12s %-14s\n" target "loss_56B" "loss_1472B_DF"
for ip in 192.168.2.50 192.168.0.50 192.168.1.50 192.168.48.1; do
  s=$(grep -o '[0-9.]*% packet loss' $H/e_s_$ip.txt | head -1); l=$(grep -o '[0-9.]*% packet loss' $H/e_l_$ip.txt | head -1)
  printf "%-14s %-12s %-14s\n" "$ip" "${s%% *}" "${l%% *}"
done
rm -f $H/e_s_*.txt $H/e_l_*.txt
P=/nfs/dockermaster/docker/MinIO/minio-data/thanos/01KSNS7SHMJME9FYMC8D1Q1WNS/index/fbb40eab-4ded-458a-9373-eeefe529807a/part.1
[ -r "$P" ] || P=$(ls /nfs/dockermaster/docker/MinIO/minio-data/thanos/*/index/*/part.1 2>/dev/null | head -1)
echo "probe file: ...${P#/nfs/dockermaster/docker/MinIO/minio-data/thanos/}"
tn(){ python3 -c 'import time;print(time.time())'; }
s=$(tn); timeout 60 dd if="$P" of=/dev/null bs=4k iflag=direct count=20 2>/dev/null; rc=$?; e=$(tn)
echo "NFS 4KB direct reads x20: rc=$rc avg_ms_per_read=$(awk -v s=$s -v e=$e 'BEGIN{printf "%.0f",(e-s)*1000/20}')"
s=$(tn); out=$(timeout 60 dd if="$P" of=/dev/null bs=1M count=4 iflag=direct 2>&1 | tail -1); e=$(tn)
echo "NFS 4MiB direct read: elapsed_s=$(awk -v s=$s -v e=$e 'BEGIN{printf "%.1f",e-s}') result=[${out:-timed out at 60s}]"
