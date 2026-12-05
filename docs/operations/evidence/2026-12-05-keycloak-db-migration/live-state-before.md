# Live state before the migration (read-only)
collected_utc: 2026-12-05T03:25:15Z
source: ssh dockermaster / dockerserver-1, docker exec psql + repmgr (read-only). Passwords redacted.

## docker ps on dockermaster
keycloak | keycloak/keycloak:26.3 | Up 12 days (healthy)
keycloak-db-0 | bitnamilegacy/postgresql-repmgr:17.6.0 | Up 12 days (healthy)
postgres-exporter-keycloak-db-0-postgres-exporter-1 | quay.io/prometheuscommunity/postgres-exporter:v0.19.1 | Up 12 days (healthy)

## docker ps on dockerserver-1
keycloak-2 | keycloak/keycloak:26.3 | Up 12 days (healthy)
postgres-exporter-keycloak-db-1-postgres-exporter-1 | quay.io/prometheuscommunity/postgres-exporter:v0.19.1 | Up 12 days (healthy)
keycloak-db-1 | bitnamilegacy/postgresql-repmgr:17.6.0 | Up 12 days (healthy)

## repmgr cluster show (keycloak-db-0)
 ID   | Name          | Role    | Status    | Upstream      | Location | Priority | Timeline | Connection string  
------+---------------+---------+-----------+---------------+----------+----------+----------+--------------------------------------------------------------------------------------------------------------------
 1000 | keycloak-db-0 | standby |   running | keycloak-db-1 | default  | 100      | 4        | user=repmgr password=REDACTED host=192.168.59.44 dbname=repmgr port=5432 connect_timeout=5
 1001 | keycloak-db-1 | primary | * running |               | default  | 100      | 4        | user=repmgr password=REDACTED host=192.168.59.54 dbname=repmgr port=5432 connect_timeout=5

## primary keycloak-db-1: version, replication, slots, sizes, settings
version
PostgreSQL 17.6 on x86_64-pc-linux-gnu, compiled by gcc (Debian 12.2.0-14+deb12u1) 12.2.0, 64-bit
(1 row)
application_name | client_addr | state | sync_state | bytes_behind
keycloak-db-0 | 192.168.59.44 | streaming | async | 0
(1 row)
slot_name | slot_type | active
repmgr_slot_1000 | physical | t
(1 row)
datname | pg_size_pretty | datcollate
postgres | 7483 kB | en_US.UTF-8
template1 | 7385 kB | en_US.UTF-8
template0 | 7329 kB | en_US.UTF-8
repmgr | 7947 kB | en_US.UTF-8
keycloak | 13 MB | en_US.UTF-8
(5 rows)
name | setting
data_checksums | off
max_wal_senders | 16
password_encryption | scram-sha-256
shared_preload_libraries | repmgr, pgaudit
wal_keep_size | 128
wal_log_hints | off
wal_sender_timeout | 0
(7 rows)
extversion
1.0
(1 row)
ldd (Debian GLIBC 2.36-9+deb12u10) 2.36

## repmgr extension version
5.5
