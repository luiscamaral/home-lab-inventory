#!/usr/bin/env bash
# Entrypoint of homelab/postgres-repmgr: one PostgreSQL 17 node of a repmgr cluster.
# It replaces the Bitnami start-up logic with the few steps this lab needs.
#
# Start-up decision (fail closed: never start a second, empty or stale primary):
#   1. PGDATA empty, a partner is primary  -> `repmgr standby clone` from it, start, register.
#   2. PGDATA empty, no primary reachable  -> wait, then exit 1. Only REPMGR_BOOTSTRAP_PRIMARY=true
#      runs initdb and starts a new empty primary (cold DR or a test cluster).
#   3. PGDATA is a standby (standby.signal) -> start, register again.
#   4. PGDATA was a primary, a partner is primary now -> `repmgr node rejoin --force-rewind`.
#      If the rejoin fails, exit 1. Fix by hand (see README.md).
#   5. PGDATA was a primary, no partner is primary -> start as primary.
# Then postgres and repmgrd run as children. If either exits, the container exits, and the restart
# policy starts it again. No secret is written to PGDATA. Passwords live in ~postgres/.pgpass.
#
# Environment:
#   REPMGR_NODE_ID, REPMGR_NODE_NAME, REPMGR_NODE_HOST   this node (id must match the cluster record)
#   REPMGR_PARTNER_NODES                                  comma list of all node addresses (self allowed)
#   REPMGR_PASSWORD                                       password of the repmgr role
#   POSTGRES_PASSWORD                                     password of the postgres superuser
#   REPMGR_BOOTSTRAP_PRIMARY (false)                      true: case 2 creates a new cluster
#   BOOTSTRAP_DB, BOOTSTRAP_USER, BOOTSTRAP_PASSWORD      app database made by a bootstrap only
#   REPMGR_PRIMARY_WAIT_SECONDS (300)                     case 2 wait before exit 1
#   REPMGR_CONNINFO_PASSWORD (false)                      true: put the repmgr password in this
#     node's cluster record, as Bitnami did. Only for a rollback to the Bitnami image, which
#     cannot read .pgpass when it registers. Leave it off otherwise.
set -Eeuo pipefail

: "${REPMGR_NODE_ID:?}" "${REPMGR_NODE_NAME:?}" "${REPMGR_NODE_HOST:?}"
: "${REPMGR_PARTNER_NODES:?}" "${REPMGR_PASSWORD:?}" "${POSTGRES_PASSWORD:?}"
REPMGR_BOOTSTRAP_PRIMARY="${REPMGR_BOOTSTRAP_PRIMARY:-false}"
REPMGR_PRIMARY_WAIT_SECONDS="${REPMGR_PRIMARY_WAIT_SECONDS:-300}"
REPMGR_CONNINFO_PASSWORD="${REPMGR_CONNINFO_PASSWORD:-false}"
PG_PORT="${PG_PORT:-5432}"

PGDATA="${PGDATA:-/var/lib/postgresql/data}"
PGBIN=/usr/lib/postgresql/17/bin
PGCONF=/etc/postgresql/postgresql.conf
RCONF=/etc/repmgr/repmgr.conf
PGHOME=/var/lib/postgresql
export PGDATA

log() { printf '%s pg-repmgr-entrypoint: %s\n' "$(date -u +%FT%TZ)" "$*" >&2; }
as_pg() { gosu postgres "$@"; }

write_config() {
  umask 077
  # .pgpass: walreceiver, repmgr and local psql read it. Rewritten on every start from the env.
  {
    printf '*:*:repmgr:repmgr:%s\n' "$REPMGR_PASSWORD"
    printf '*:*:replication:repmgr:%s\n' "$REPMGR_PASSWORD"
    printf '*:*:*:postgres:%s\n' "$POSTGRES_PASSWORD"
  } > "$PGHOME/.pgpass"
  chown postgres:postgres "$PGHOME/.pgpass"
  chmod 600 "$PGHOME/.pgpass"

  local pw=""
  [ "$REPMGR_CONNINFO_PASSWORD" = true ] && pw=" password=${REPMGR_PASSWORD}"
  cat > "$RCONF" <<EOF
node_id=${REPMGR_NODE_ID}
node_name='${REPMGR_NODE_NAME}'
conninfo='host=${REPMGR_NODE_HOST} port=${PG_PORT} user=repmgr dbname=repmgr connect_timeout=5${pw}'
data_directory='${PGDATA}'
pg_bindir='${PGBIN}'
use_replication_slots=yes
location='default'
priority=100
failover=automatic
promote_command='${PGBIN}/repmgr standby promote -f ${RCONF}'
follow_command='${PGBIN}/repmgr standby follow -f ${RCONF} --upstream-node-id=%n'
reconnect_attempts=3
reconnect_interval=5
monitor_interval_secs=2
log_level=INFO
repmgrd_pid_file='/run/repmgr/repmgrd.pid'
EOF
  chown postgres:postgres "$RCONF"
  chmod 600 "$RCONF"
  umask 022
}

# PGDATA/postgresql.conf only includes the image config. pg_rewind and repmgr run postgres with
# PGDATA alone, so the settings must be reachable from there (a -c config_file flag is not enough).
link_config() {
  printf "include '%s'\n" "$PGCONF" > "$PGDATA/postgresql.conf"
  chown postgres:postgres "$PGDATA/postgresql.conf"
  chmod 600 "$PGDATA/postgresql.conf"
}

# Prints "primary", "standby" or "down" for one address.
node_role() {
  local r
  r=$(as_pg psql "host=$1 port=${PG_PORT} user=repmgr dbname=repmgr connect_timeout=3" \
        -XAtqc 'select pg_is_in_recovery()' 2>/dev/null) || { echo down; return; }
  case "$r" in f) echo primary ;; t) echo standby ;; *) echo down ;; esac
}

# Prints the address of a partner (not this node) that is primary now, or nothing.
find_partner_primary() {
  local h
  IFS=',' read -ra hosts <<< "$REPMGR_PARTNER_NODES"
  for h in "${hosts[@]}"; do
    h="${h// /}"
    [ -z "$h" ] || [ "$h" = "$REPMGR_NODE_HOST" ] && continue
    if [ "$(node_role "$h")" = primary ]; then echo "$h"; return; fi
  done
}

bootstrap_primary() {
  log "REPMGR_BOOTSTRAP_PRIMARY=true and no primary found: creating a new cluster in $PGDATA"
  local pwfile
  pwfile=$(mktemp)
  printf '%s\n' "$POSTGRES_PASSWORD" > "$pwfile"
  chown postgres "$pwfile"
  as_pg "$PGBIN/initdb" -D "$PGDATA" --username=postgres --pwfile="$pwfile" \
    --encoding=UTF8 --locale=en_US.UTF-8 --data-checksums --auth=md5 >/dev/null
  rm -f "$pwfile"
  link_config
  as_pg "$PGBIN/pg_ctl" -D "$PGDATA" -o "-c listen_addresses=127.0.0.1" -w start >/dev/null
  as_pg psql -h 127.0.0.1 -U postgres -d postgres -XAq -v ON_ERROR_STOP=1 <<'SQL'
\getenv rpw REPMGR_PASSWORD
CREATE ROLE repmgr WITH SUPERUSER LOGIN REPLICATION PASSWORD :'rpw';
CREATE DATABASE repmgr OWNER repmgr;
SQL
  if [ -n "${BOOTSTRAP_DB:-}" ] && [ -n "${BOOTSTRAP_USER:-}" ] && [ -n "${BOOTSTRAP_PASSWORD:-}" ]; then
    as_pg psql -h 127.0.0.1 -U postgres -d postgres -XAq -v ON_ERROR_STOP=1 <<'SQL'
\getenv au BOOTSTRAP_USER
\getenv apw BOOTSTRAP_PASSWORD
\getenv adb BOOTSTRAP_DB
CREATE ROLE :"au" WITH LOGIN PASSWORD :'apw';
CREATE DATABASE :"adb" OWNER :"au";
SQL
  fi
  # main() registers the node after the real start (it needs the node address, not 127.0.0.1).
  as_pg "$PGBIN/pg_ctl" -D "$PGDATA" -m fast -w stop >/dev/null
}

prepare_data() {
  install -d -o postgres -g postgres -m 0700 "$PGDATA"
  if [ -z "$(ls -A "$PGDATA")" ]; then
    local primary="" waited=0
    while :; do
      primary=$(find_partner_primary)
      [ -n "$primary" ] && break
      if [ "$REPMGR_BOOTSTRAP_PRIMARY" = true ]; then bootstrap_primary; STATE=primary; return; fi
      if [ "$waited" -ge "$REPMGR_PRIMARY_WAIT_SECONDS" ]; then
        log "PGDATA is empty and no partner is primary after ${waited}s. Refusing to start (fail closed)."
        exit 1
      fi
      log "PGDATA is empty; waiting for a primary among ${REPMGR_PARTNER_NODES}"
      sleep 10; waited=$((waited + 10))
    done
    log "PGDATA is empty: cloning a standby from primary $primary"
    as_pg "$PGBIN/repmgr" -h "$primary" -p "$PG_PORT" -U repmgr -d repmgr -f "$RCONF" \
      standby clone --fast-checkpoint
    STATE=standby
    return
  fi

  chown -R postgres:postgres "$PGDATA"
  chmod 0700 "$PGDATA"
  link_config
  if [ -f "$PGDATA/standby.signal" ]; then
    STATE=standby
    return
  fi

  local primary
  primary=$(find_partner_primary)
  if [ -n "$primary" ]; then
    log "this node was a primary, but $primary is primary now: rejoining as a standby (pg_rewind)"
    if ! as_pg "$PGBIN/repmgr" -f "$RCONF" node rejoin --force-rewind --config-files=postgresql.conf \
        -d "host=$primary port=$PG_PORT user=repmgr dbname=repmgr connect_timeout=5"; then
      log "node rejoin failed. Refusing to start a second primary. See README.md (re-clone)."
      exit 1
    fi
    # rejoin started postgres through pg_ctl. Stop it, because it runs in the foreground below.
    as_pg "$PGBIN/pg_ctl" -D "$PGDATA" -m fast -w stop >/dev/null
    STATE=standby
    return
  fi
  STATE=primary
}

PG_PID=""
RD_PID=""
shutdown() {
  local code="${1:-0}"
  log "stopping (exit code $code)"
  [ -n "$RD_PID" ] && kill -TERM "$RD_PID" 2>/dev/null || true
  [ -n "$PG_PID" ] && kill -INT "$PG_PID" 2>/dev/null || true
  wait 2>/dev/null || true
  exit "$code"
}

main() {
  write_config
  STATE=""
  prepare_data
  log "starting postgres as $STATE"

  trap 'shutdown 0' TERM INT
  link_config
  gosu postgres "$PGBIN/postgres" -D "$PGDATA" &
  PG_PID=$!

  local _
  for _ in $(seq 1 600); do
    as_pg pg_isready -q -h 127.0.0.1 -p "$PG_PORT" && break
    kill -0 "$PG_PID" 2>/dev/null || { log "postgres exited during start-up"; exit 1; }
    sleep 1
  done

  # Keep the cluster record in line with this node's settings. A failure here is not fatal.
  if [ "$STATE" = primary ]; then
    as_pg "$PGBIN/repmgr" -f "$RCONF" primary register --force || log "WARNING: primary register failed"
  else
    as_pg "$PGBIN/repmgr" -f "$RCONF" standby register --force || log "WARNING: standby register failed"
  fi

  gosu postgres "$PGBIN/repmgrd" -f "$RCONF" --daemonize=false &
  RD_PID=$!
  log "postgres pid $PG_PID and repmgrd pid $RD_PID running"

  set +e
  wait -n "$PG_PID" "$RD_PID"
  local rc=$?
  log "a child exited (rc=$rc); stopping the other one so the container restarts"
  shutdown 1
}

main "$@"
