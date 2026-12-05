#!/usr/bin/env bash
# Signed S3 checks with the thanos service account. Prints HTTP codes only. No secrets.
set -u
export VAULT_ADDR=http://192.168.59.25:8200
VAULT_TOKEN=$(security find-generic-password -w -a lamaral -s vault-root-token); export VAULT_TOKEN
AK=$(vault kv get -field=access_key secret/homelab/thanos/s3)
SK=$(vault kv get -field=secret_key secret/homelab/thanos/s3)
OBJ=${1:-01KQQ5MYFBNMGEXW1KER79EMZ7/meta.json}
for ep in https://s3.d.lcamaral.com http://192.168.59.17:9000 http://192.168.59.37:9000; do
  for i in 1 2 3; do
    hb=$(curl -s -o /dev/null -m 20 -w '%{http_code}' -I --aws-sigv4 "aws:amz:us-east-1:s3" -u "$AK:$SK" "$ep/thanos")
    go=$(curl -s -o /dev/null -m 30 -w '%{http_code}' --aws-sigv4 "aws:amz:us-east-1:s3" -u "$AK:$SK" "$ep/thanos/$OBJ")
    echo "$(date -u +%FT%TZ) $ep try=$i HEAD-bucket=$hb GET-$OBJ=$go"
  done
done
