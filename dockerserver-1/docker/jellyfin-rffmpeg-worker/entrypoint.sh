#!/bin/sh
# Start sshd in the foreground for the Jellyfin rffmpeg worker container.
set -eu

mkdir -p /run/sshd
chmod 0755 /run/sshd

exec /usr/sbin/sshd -D -e -f /etc/ssh/sshd_config
