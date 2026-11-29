#!/bin/sh
# Entrypoint of the CraftAudible LAB runner image.
# mbx accepts plain http only on loopback, so forward 127.0.0.1:9000 to minio-1 (192.168.59.17), then
# start the stock entrypoint of myoung34/github-runner.
socat TCP-LISTEN:9000,bind=127.0.0.1,fork,reuseaddr TCP:192.168.59.17:9000 &
exec /entrypoint.sh "$@"
