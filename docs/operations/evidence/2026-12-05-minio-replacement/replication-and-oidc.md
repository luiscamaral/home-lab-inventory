# Why minio-1 and minio-2 differ, and the OIDC check

- Collected: 2026-12-05T03:52Z to 04:05Z by agent `p0-minio`. Read-only.
- Sources: `mc` inside both Silo containers. I removed the alias after each run.
  Also the Keycloak admin API (read only) and `curl` from inside the containers.
- Raw numbers: `replication-compare.txt`.

## 1. Is the `thanos` bucket replicated?

Yes. Observed:

- Both sites have a site-replication rule on `thanos` (`mc replicate export l/thanos`).
  The rule enables `DeleteReplication` and `DeleteMarkerReplication`.
- 5,345 objects are on both sites with the same size.
- Every object written since October 2026 is on both sites.
- Keys on one site only date from May to September 2026.
- Since the switch to Silo (03:27Z) no write happened yet, so the replication counters show 0. Errors: 0.

## 2. Where the difference comes from

| Set | Objects | Size | Last modified |
| --- | --- | --- | --- |
| On both | 5,345 | | 2026-05 to 2026-12 |
| Only on m1 | 1,471 (239 blocks) | 99 GiB | 2026-05 to 2026-09 |
| Only on m2 | 5,842 (2,302 blocks) | 50 GiB | 2026-05 to 2026-08 |
| m2 blocks with `meta.json` but no `index` | 559 blocks | | |

Direct observations:

- On 2026-11-05 an agent rebuilt minio-2 from an empty data folder.
  Source: `docs/network/evidence/2026-11-28-minio-health-recheck/00-summary.md`.
- Example "only on m2": `01KQQ5MYFBNMGEXW1KER79EMZ7/meta.json`. m1 holds two versions.
  The PUT of 2026-05-10 has replication status `COMPLETED`, so it was written on m1. A delete marker follows on 2026-05-12. m2 holds only the PUT
  version (status `REPLICA`) and no delete marker.
- Example "only on m1": `01M3T1VYQFR1KTHPJBEXMQ97JS/index` (2026-09-30). On m1 its status is `REPLICA`, so it was
  written on m2 first. m2 has no version of it at all.
- The compactor writes and deletes through minio-2 (`objstore-ds2.yml.tftpl`, endpoint `192.168.59.37`).

Hypothesis that fits all of the above (not proven):

1. Before 2026-11-05, the compactor on ds-2 wrote new blocks on m2 and deleted old ones there.
   Replication copied both to m1.
   On m1 those objects and delete markers carry the status `REPLICA`.
2. The rebuild on 2026-11-05 emptied m2. Replication then refilled m2 from m1.
   It copied objects that were written on m1 (sidecar-1 uploads). It skipped objects and delete markers that have the status `REPLICA` on m1.
   MinIO does not send a replica back to its origin.
3. Result: m2 got back old sidecar blocks, but not the compactor's deletes. So it shows thousands of blocks that are deleted
   on m1, some only in part (559 blocks with no `index`). m2 also lacks the compactor's own output from July to September (99 GiB).

Which site is right: m1. It holds the compactor's output and its deletes. `thanos-store` and sidecar-1 already read m1.

Not established: the exact replication mechanism used on 2026-11-05 (resync or normal catch-up), and whether Silo
behaves the same. Neither site's resync status survived the restart (`No replication resync status available`).

## 3. Console login through Keycloak

| Check | Result |
| --- | --- |
| Discovery document from inside minio-1 | HTTP 200 in 0.05 s, issuer `https://auth.cf.lcamaral.com/realms/homelab` |
| Discovery document from inside minio-2 | HTTP 200 in 0.08 s |
| Silo OIDC settings (`mc admin config get l identity_openid`) | unchanged, set by the stack environment. `client_id=minio`, `claim_name=policy`, `scopes=openid,email`, dynamic redirect on |
| Console login page `https://minio.cf.lcamaral.com/api/v1/login` | offers "Login with Keycloak", redirect to `auth.cf.lcamaral.com`, `client_id=minio`, callback `https://minio.cf.lcamaral.com/oauth_callback` |
| Keycloak client `minio` (admin API, read only) | enabled, confidential, standard flow, redirect URIs `https://minio.d.lcamaral.com/*` and `https://minio.cf.lcamaral.com/*`, mapper `minio-policy-mapper` puts client roles in claim `policy` |

The Keycloak client is not in IaC in this repo (no `minio` client in `terraform/portainer/keycloak*.tf`). I changed nothing in Keycloak.
I did not do a full browser login.

## 4. First Thanos uploads through Silo (check 12 of the window)

Collected 2026-12-05T06:14Z. Read-only.

| Sidecar | Log line | Block | Readable on |
| --- | --- | --- | --- |
| sidecar-1 (ds-1, writes to minio-1) | 05:00:15Z `upload new block` | `01M9295J7AGC5R6G0EGPHHD0ED` | minio-1, minio-2, `s3.d` (HTTP 200) |
| sidecar-2 (NAS, writes through `s3.d`) | 05:00:32Z `upload new block` | `01M9295J6EGXA7H1T3ERZ86V6Y` | minio-1, minio-2, `s3.d` (HTTP 200) |

Both new blocks reached both sites, so replication of new writes works on Silo.
Both sidecars logged `failed to get Prometheus flags` at 03:59Z to 04:00Z. Prometheus was restarting then. That is not from this change.
