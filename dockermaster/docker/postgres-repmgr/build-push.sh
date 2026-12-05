#!/usr/bin/env bash
# Build homelab/postgres-repmgr on a Docker host and push it to zot.
# Run it from a clean checkout of merged main (rule #1), before the stack apply that uses the tag.
#
#   VAULT_ADDR=http://192.168.59.25:8200 VAULT_TOKEN=... \
#     dockermaster/docker/postgres-repmgr/build-push.sh [docker-host]
#
# The zot admin login comes from Vault (secret/homelab/zot) and reaches the host on stdin only.
# It lives in a temporary DOCKER_CONFIG that is removed on exit. The script refuses to overwrite
# a tag that already exists in zot: bump the -rN suffix instead.
set -euo pipefail

TAG="17.12-repmgr5.5.1-r1"
REF="zot.d.lcamaral.com/homelab/postgres-repmgr:${TAG}"
HOST="${1:-dockermaster}"
HERE="$(cd "$(dirname "$0")" && pwd)"

if [ -n "$(git -C "$HERE" status --porcelain -- .)" ]; then
  echo "refusing: uncommitted changes in $HERE" >&2
  exit 1
fi
: "${VAULT_ADDR:?}" "${VAULT_TOKEN:?}"
ZOT_USER=$(vault kv get -field=admin_user secret/homelab/zot)

CTX="/tmp/postgres-repmgr-build-$$"
# shellcheck disable=SC2029  # CTX is meant to expand on this side.
COPYFILE_DISABLE=1 tar -C "$HERE" -czf - Containerfile postgresql.conf pg_hba.conf pg-repmgr-entrypoint.sh \
  | ssh "$HOST" "mkdir -p '$CTX' && tar -xzf - -C '$CTX'"

# shellcheck disable=SC2029  # REF, CTX and ZOT_USER are meant to expand on this side.
# `vault kv get -field` prints no newline. Without the echo, `read` fails and set -e ends the build quietly.
{ vault kv get -field=admin_password secret/homelab/zot; echo; } | ssh "$HOST" "bash -c '
  set -euo pipefail
  D=\$(mktemp -d); export DOCKER_CONFIG=\$D; trap \"rm -rf \$D $CTX\" EXIT
  read -r PW
  printf %s \"\$PW\" | docker login zot.d.lcamaral.com -u \"$ZOT_USER\" --password-stdin >/dev/null
  if docker manifest inspect \"$REF\" >/dev/null 2>&1; then echo \"refusing: $REF already exists\" >&2; exit 1; fi
  docker build --pull -t \"$REF\" -f $CTX/Containerfile $CTX
  docker run --rm --entrypoint sh \"$REF\" -c \"postgres -V && repmgr --version\"
  docker push \"$REF\" | tail -1
'"
