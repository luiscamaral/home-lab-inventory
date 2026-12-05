#!/usr/bin/env bash
# Scratch rehearsal of the Bitnami -> homelab/postgres-repmgr migration. Run ON a Docker host:
#
#   ssh dockermaster 'bash -s' < rehearse.sh IMAGE [DUMP]
#   (or copy it over and run: ./rehearse.sh local/postgres-repmgr:test /path/keycloak.dump)
#
# Everything is scratch: containers kcdb-reh-*, an --internal bridge network 10.250.250.0/24,
# data in /tmp/kcdb-rehearsal, random throw-away passwords. Live nodes are not touched.
# Steps: Bitnami pair (db-1 primary, like live) -> load dump -> write probe -> new db-0 clones
# from Bitnami -> stop Bitnami primary (switchover) -> new db-1 clones -> crash failover + pg_rewind
# rejoin, both ways -> zero-loss check -> cold restart -> fail-closed check -> rollback drill
# (Bitnami node clones from a new primary) -> clean-up.
set -uo pipefail
IMG="${1:?image}"
DUMP="${2:-}"
BITNAMI=bitnamilegacy/postgresql-repmgr:17.6.0
R=/tmp/kcdb-rehearsal
NET=kcdb-reh
A=10.250.250.10
B=10.250.250.11
export SUDO_ASKPASS="${SUDO_ASKPASS:-$HOME/.config/bin/answer}"

say() { printf '\n== %s %s\n' "$(date -u +%T)" "$*"; }
redact() { sed -E 's/password=[^ '\'']+/password=REDACTED/g; s/\x1b\[[0-9;]*m//g'; }
psql_in() { local c=$1; shift; docker exec -e PGPASSWORD="$PGPW" "$c" psql -h 127.0.0.1 -U postgres -XAt "$@"; }
recovery() { psql_in "$1" -c "select pg_is_in_recovery()" 2>/dev/null; }
wait_rec() { for _ in $(seq 1 180); do [ "$(recovery "$1")" = "$2" ] && { echo "$1 pg_is_in_recovery=$2 at $(date -u +%T)"; return 0; }; sleep 1; done; echo "TIMEOUT waiting for $1=$2"; return 1; }
show() { docker exec "$1" gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show 2>&1 | redact; }
repl() { psql_in "$1" -c "select application_name,state,pg_wal_lsn_diff(pg_current_wal_lsn(),replay_lsn) from pg_stat_replication"; }
fresh() { sudo -A rm -rf "${R:?}/$1"; mkdir -p "$R/$1"; [ "${2:-}" = bitnami ] && sudo -A chown 1001:1001 "$R/$1"; true; }

old() { # node ip primary_host dir
  docker run -d --name "kcdb-reh-old-$1" --network $NET --ip "$2" -v "$R/$4:/bitnami/postgresql" \
    -e POSTGRESQL_POSTGRES_PASSWORD="$PGPW" -e POSTGRESQL_USERNAME=keycloak -e POSTGRESQL_PASSWORD="$APPPW" \
    -e POSTGRESQL_DATABASE=keycloak -e REPMGR_PASSWORD="$RPW" -e REPMGR_PRIMARY_HOST="$3" -e REPMGR_PRIMARY_PORT=5432 \
    -e REPMGR_PARTNER_NODES=$A,$B -e REPMGR_NODE_NAME="db-$1" -e REPMGR_NODE_NETWORK_NAME="$2" \
    -e REPMGR_PORT_NUMBER=5432 -e REPMGR_USERNAME=repmgr -e REPMGR_DATABASE=repmgr -e POSTGRESQL_PORT_NUMBER=5432 \
    -e POSTGRESQL_PGCTLTIMEOUT=600 -e "POSTGRESQL_EXTRA_FLAGS=-c wal_sender_timeout=0" $BITNAMI >/dev/null
}
new() { # node id ip dir [extra env...]
  local n=$1 id=$2 ip=$3 dir=$4; shift 4
  docker run -d --name "kcdb-reh-new-$n" --network $NET --ip "$ip" -v "$R/$dir:/var/lib/postgresql/data" \
    -e POSTGRES_PASSWORD="$PGPW" -e REPMGR_PASSWORD="$RPW" -e REPMGR_NODE_ID="$id" -e REPMGR_NODE_NAME="db-$n" \
    -e REPMGR_NODE_HOST="$ip" -e REPMGR_PARTNER_NODES=$A,$B "$@" "$IMG" >/dev/null
}
cleanup() {
  docker rm -f kcdb-reh-old-0 kcdb-reh-old-1 kcdb-reh-new-0 kcdb-reh-new-1 kcdb-reh-rb-0 kcdb-reh-probe >/dev/null 2>&1
  docker network rm $NET >/dev/null 2>&1
  sudo -A rm -rf "${R:?}"
}

cleanup; mkdir -p $R; umask 077
PGPW=$(openssl rand -hex 12); APPPW=$(openssl rand -hex 12); RPW=$(openssl rand -hex 12)
docker network create --internal --subnet 10.250.250.0/24 $NET >/dev/null
echo "image: $IMG $(docker image inspect "$IMG" --format '{{.Id}}')"

say "R1 Bitnami pair: db-1 primary, db-0 standby (like live)"
fresh old-1 bitnami; fresh old-0 bitnami
old 1 $B $B old-1; wait_rec kcdb-reh-old-1 f; sleep 10
old 0 $A $B old-0; wait_rec kcdb-reh-old-0 t; sleep 5
repl kcdb-reh-old-1

if [ -n "$DUMP" ]; then
  say "R1b load the keycloak dump into the Bitnami primary"
  psql_in kcdb-reh-old-1 -c "drop database keycloak" -c "create database keycloak owner keycloak" >/dev/null
  docker exec -i -e PGPASSWORD="$PGPW" kcdb-reh-old-1 pg_restore -h 127.0.0.1 -U postgres -d keycloak --no-owner --role=keycloak --exit-on-error < "$DUMP" && echo RESTORE_OK
fi
psql_in kcdb-reh-old-1 -d keycloak -c "create table reh_probe(seq bigint primary key, ts timestamptz default now(), via inet default inet_server_addr())" >/dev/null
docker run -d --name kcdb-reh-probe --network $NET -e PGPASSWORD="$PGPW" --entrypoint bash "$IMG" -c '
  s=0; while :; do s=$((s+1))
    if o=$(psql "host='$A,$B' user=postgres dbname=keycloak target_session_attrs=read-write connect_timeout=2" -XAtqc "insert into reh_probe(seq) values ($s) returning inet_server_addr()" 2>&1)
    then echo "$(date -u +%T) ok $s $o"; else echo "$(date -u +%T) FAIL $s"; fi; sleep 0.5; done' >/dev/null

say "R3 replace Bitnami standby db-0 by the new image on an empty PGDATA"
docker stop -t 30 kcdb-reh-old-0 >/dev/null
fresh new-0; new 0 1000 $A new-0; wait_rec kcdb-reh-new-0 t; sleep 5
show kcdb-reh-new-0; repl kcdb-reh-old-1

say "R4 planned switchover: stop the Bitnami primary db-1"
docker stop -t 60 kcdb-reh-old-1 >/dev/null; echo "stopped at $(date -u +%T)"
wait_rec kcdb-reh-new-0 f

say "R5 rebuild db-1 on the new image on an empty PGDATA"
fresh new-1; new 1 1001 $B new-1; wait_rec kcdb-reh-new-1 t; sleep 5
show kcdb-reh-new-0; repl kcdb-reh-new-0

say "F1 crash failover: docker kill primary db-0, then start it again (pg_rewind rejoin)"
docker kill kcdb-reh-new-0 >/dev/null; wait_rec kcdb-reh-new-1 f; sleep 3
docker start kcdb-reh-new-0 >/dev/null; wait_rec kcdb-reh-new-0 t; sleep 5
docker logs --since 2m kcdb-reh-new-0 2>&1 | grep -E "entrypoint|NODE REJOIN|files copied|ERROR" | redact
show kcdb-reh-new-1; repl kcdb-reh-new-1

say "F2 graceful failover: docker stop primary db-1, then start it again"
docker stop -t 60 kcdb-reh-new-1 >/dev/null; wait_rec kcdb-reh-new-0 f; sleep 3
docker start kcdb-reh-new-1 >/dev/null; wait_rec kcdb-reh-new-1 t; sleep 5
docker logs --since 2m kcdb-reh-new-1 2>&1 | grep -E "entrypoint|NODE REJOIN|files copied|ERROR" | redact
show kcdb-reh-new-0; repl kcdb-reh-new-0

say "Z zero-loss check"
docker stop kcdb-reh-probe >/dev/null
docker logs kcdb-reh-probe 2>&1 | awk '$2=="ok"{print $3}' | sort -n > $R/ok.txt
psql_in kcdb-reh-new-0 -d keycloak -c "select seq from reh_probe" | sort -n > $R/db.txt
echo "acknowledged writes: $(wc -l < $R/ok.txt), failed attempts: $(docker logs kcdb-reh-probe 2>&1 | grep -c FAIL), acknowledged but missing: $(comm -23 $R/ok.txt $R/db.txt | wc -l)"
docker logs kcdb-reh-probe 2>&1 | awk '$2=="FAIL"{if(!s)s=$1; e=$1} $2=="ok"&&s{print "write gap " s " to " e; s=""}'
psql_in kcdb-reh-new-1 -d keycloak -c "select count(*) from reh_probe"
[ -n "$DUMP" ] && psql_in kcdb-reh-new-1 -d keycloak -c "select 'user_entity', count(*) from user_entity" -c "select 'client', count(*) from client"

say "C cold restart: stop standby, then primary, start both at once"
docker stop kcdb-reh-new-1 >/dev/null; docker stop kcdb-reh-new-0 >/dev/null
docker start kcdb-reh-new-0 kcdb-reh-new-1 >/dev/null; sleep 20
echo "db-0 recovery=$(recovery kcdb-reh-new-0) db-1 recovery=$(recovery kcdb-reh-new-1)"

say "X fail closed: empty PGDATA and no reachable primary (db-1 stopped, db-0 stopped)"
docker stop kcdb-reh-new-0 kcdb-reh-new-1 >/dev/null
fresh x; docker run --name kcdb-reh-rb-0 --network $NET --ip $A -v $R/x:/var/lib/postgresql/data \
  -e POSTGRES_PASSWORD="$PGPW" -e REPMGR_PASSWORD="$RPW" -e REPMGR_NODE_ID=1000 -e REPMGR_NODE_NAME=db-0 \
  -e REPMGR_NODE_HOST=$A -e REPMGR_PARTNER_NODES=$A,$B -e REPMGR_PRIMARY_WAIT_SECONDS=20 "$IMG" 2>&1 | tail -1
echo "exit code: $(docker inspect kcdb-reh-rb-0 --format '{{.State.ExitCode}}')"; docker rm kcdb-reh-rb-0 >/dev/null
docker start kcdb-reh-new-0 kcdb-reh-new-1 >/dev/null; sleep 15

say "RB rollback drill: Bitnami db-0 on an empty dir clones from the new primary (REPMGR_CONNINFO_PASSWORD=true)"
P=$( [ "$(recovery kcdb-reh-new-0)" = f ] && echo 0 || echo 1 )
S=$((1 - P)); PIP=$( [ "$P" = 0 ] && echo $A || echo $B ); SIP=$( [ "$S" = 0 ] && echo $A || echo $B )
echo "primary is db-$P"
docker rm -f "kcdb-reh-new-$P" >/dev/null; new "$P" $((1000 + P)) "$PIP" "new-$P" -e REPMGR_CONNINFO_PASSWORD=true; wait_rec "kcdb-reh-new-$P" f
docker rm -f "kcdb-reh-new-$S" >/dev/null; fresh rb bitnami
docker run -d --name kcdb-reh-rb-0 --network $NET --ip "$SIP" -v $R/rb:/bitnami/postgresql \
  -e POSTGRESQL_POSTGRES_PASSWORD="$PGPW" -e POSTGRESQL_USERNAME=keycloak -e POSTGRESQL_PASSWORD="$APPPW" \
  -e POSTGRESQL_DATABASE=keycloak -e REPMGR_PASSWORD="$RPW" -e REPMGR_PRIMARY_HOST="$PIP" -e REPMGR_PRIMARY_PORT=5432 \
  -e REPMGR_PARTNER_NODES=$A,$B -e REPMGR_NODE_NAME="db-$S" -e REPMGR_NODE_NETWORK_NAME="$SIP" -e REPMGR_PORT_NUMBER=5432 \
  -e REPMGR_USERNAME=repmgr -e REPMGR_DATABASE=repmgr -e POSTGRESQL_PORT_NUMBER=5432 $BITNAMI >/dev/null
wait_rec kcdb-reh-rb-0 t; sleep 5
show "kcdb-reh-new-$P"; repl "kcdb-reh-new-$P"
psql_in kcdb-reh-rb-0 -d keycloak -c "select 'rows on Bitnami standby', count(*) from reh_probe"

say "clean-up"
cleanup; echo "rehearsal finished"
