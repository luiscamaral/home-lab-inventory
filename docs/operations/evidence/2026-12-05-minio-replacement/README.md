# MinIO replacement research, 2026-12-05

- Collected: 2026-12-05T02:39Z to 02:55Z by agent `p0-minio`.
- Scope: public registries and project pages, and read-only checks on ds-1, ds-2 and the NAS.
- Changes: none to any service. Two side effects: (1) I pulled `pgsty/silo:RELEASE.2026-11-12T00-00-00Z`
  on ds-1 and ran it once with `--rm` to read its files. (2) I set a temporary `mc` alias inside both
  MinIO containers to read their state, and then removed it (`mc alias rm l`).
- Secrets: none printed or saved. The root login came from the container's own environment.

## 1. Upstream MinIO state (observed)

| Check | Command | Result |
| --- | --- | --- |
| GitHub repo | `gh api repos/minio/minio` | `archived=true`, licence AGPL-3.0 |
| Last release | `gh api repos/minio/minio/releases` | `RELEASE.2025-10-15T17-29-55Z` (2025-10-16) |
| Docker Hub tags | `hub.docker.com/v2/repositories/minio/minio/tags` | `{"message": "object not found"}` |
| quay.io tags | `quay.io/api/v1/repository/minio/minio/tag/` | empty answer |
| Live version | `minio --version` in `minio-minio-1` | `RELEASE.2025-09-07T16-13-09Z`, image `sha256:69b2ec20…` on both sites |

## 2. Candidates (observed on 2026-12-05)

| Project | Repo state | Last release | Image on public registry | Licence |
| --- | --- | --- | --- | --- |
| PGSTY Silo (fork of MinIO, was `pgsty/minio`) | active, pushed 2026-12-04 | `RELEASE.2026-11-12T00-00-00Z` (2026-11-12). 12 releases since 2026-03 | `docker.io/pgsty/silo`, tag pushed 2026-11-12, index digest `sha256:c20d1123…f329`, 6.7 M pulls | AGPL-3.0, no CLA |
| `pgsty/minio` image (old name) | renamed to Silo on 2026-08-06 | `RELEASE.2026-08-04` | stops at 2026-08-04, does not redirect | AGPL-3.0 |
| OpenMaxIO object browser | pushed 2025-06-24 | none | `openmaxio/openmaxio-object-browser`: not found | AGPL-3.0 |
| RustFS | active | 1.0.7 (2026-11-26) | `rustfs/rustfs:1.0.7` | Apache-2.0 |
| SeaweedFS | active | 4.56 (2026-11-30), weekly | `chrislusf/seaweedfs` | Apache-2.0 |
| Garage | active | v2.6.0 (2026-11-24), v3.0.0-beta1 | `dxflrs/garage:v2.6.0` | AGPL-3.0 |
| Ceph RGW | active | not checked | `quay.io/ceph/ceph` | LGPL |

Sources:

- `gh api repos/<repo>` and `/releases`, the Docker Hub tag API, the `git.deuxfleurs.fr` release API.
- Silo: README (github.com/pgsty/silo), migration guide (silo.pgsty.com/compatibility/migration/),
  IAM upgrade guide (silo.pgsty.com/operations/replication/iam-upgrade/), 20261112 release notes.
- RustFS docs (OIDC with Keycloak, site replication). SeaweedFS IAM PRs #7160 and #8104. Garage admin API docs.

## 3. Silo image facts (observed on ds-1)

```
docker image inspect pgsty/silo:RELEASE.2026-11-12T00-00-00Z
user=(root) ep=[/usr/bin/docker-entrypoint.sh] cmd=[silo] healthcheck=<none>
silo version RELEASE.2026-11-12T00-00-00Z (commit-id=44e848fedf8cec3d8c0da4b1aa8422390a2b7a8b)
/usr/bin/curl present, /usr/bin/mcli present, /usr/bin/mc -> mcli
entrypoint maps a leading "server" argument to "silo server"
```

The old image also runs as root with the same entrypoint path. So the current `command: server /data --console-address ":9001"`
and the `curl` health check keep working.

## 4. Live MinIO layout (observed 2026-12-05T02:40Z)

- `.minio.sys/format.json` on minio-1: `"format":"xl-single"`. Silo loads `xl` and `xl-single`. The removed `fs` mode does not apply.
- Both sites: 1 drive OK, uptime 6 days, version `2025-09-07T16:13:09Z`.
- Site replication: m1 `http://192.168.59.17:9000`, m2 `http://192.168.59.37:9000`.
- Buckets on both sites: `firmware`, `homelab`, `mbx-craftaudible`, `obsidian`, `testbucket2`, `tfstate`, `thanos`,
  `thanos-k8s-lab`, `velero-k8s-lab`.
- Root service accounts: m1 has 4 (`YYZBLFS4…`, `site-replicator-0`, `DFHMZHBS…`, `POEU0GMV…`). m2 has 3 and lacks `YYZBLFS4…`.
  This matches the known gap in `docs/network/evidence/2026-11-28-minio-health-recheck/00-summary.md`. Another branch
  (`fix/minio-service-accounts`) works on it. I did not change it.
- NAS: data lives on share `servers`, `/volume2` is **btrfs**, 25 T, 91 % used, 2.5 T free.
  `/volume2/@sharesnap/` has no `servers` folder, so this share has no snapshots now. `synosharesnapshot` exists on the NAS.

## 5. Consumers found in the repo (`origin/main` at `bcba89f`)

| Consumer | File | Endpoint |
| --- | --- | --- |
| Thanos sidecar + store (ds-1) | `stacks/objstore-ds1.yml.tftpl` | `192.168.59.17:9000` |
| Thanos compact + rule (ds-2) | `stacks/objstore-ds2.yml.tftpl` | `192.168.59.37:9000` |
| Thanos sidecar (NAS) | `stacks/objstore-nas.yml.tftpl` | `s3.d.lcamaral.com:443` |
| Prometheus x2 scrape job `minio` | `locals.tf` lines ~261, ~741 | `/minio/v2/metrics/cluster` on .17 and .37 |
| Alert `MinIOBucketCapacityForecastExhausted` | `stacks/thanos-rules.yml` | metric `minio_cluster_capacity_usable_free_bytes` |
| Grafana | `grafana-dashboards/minio-cluster.json`, `homelab-glass.json`, `thanos-prometheus.json` | `minio_*` metrics |
| nginx | `vhost.d/s3.d.lcamaral.com.conf` | upstreams .17/.37 ports 9000 and 9001 |
| Cloudflare tunnel | `terraform/cloudflare/main.tf` | `s3.cf`, `minio.cf` |
| Keycloak OIDC client `minio` | `stacks/minio*.yml`, `terraform/minio/oidc.tf` | claim `policy` |
| IAM policies | `terraform/minio/policies.tf`, `minio/policies/*.json` | aminueza/minio provider |
| Service accounts | `scripts/sync-minio-service-accounts.py`, `minio/service-accounts.json` | both sites |
| CraftAudible runner cache | `stacks/github-runner-craftaudible.yml`, `terraform/mbx-craftaudible/` | `192.168.59.17:9000` via socat |
| Lab buckets | `terraform/lab-buckets/` | `s3.d.lcamaral.com` |
| Vault | `vault.tf`: `homelab/minio`, `homelab/thanos/s3`, `homelab/minio/metrics_jwt` | |

Not checked: clients outside this repo (Obsidian sync, WiFi-probe firmware fetch, k8s lab Velero/Thanos at run time),
and the live Keycloak client settings.

## 6. Hypotheses and unknowns

- Hypothesis: Silo on the same data path fixes the stale image but not the drive flapping. The flapping comes from the NAS
  network path (2026-11-28 evidence), not from the server software.
- Unknown: how long Silo's first start takes on 732 GiB over the flaky NFS path. Its first start may write IAM revision
  records into `.minio.sys` ("write burst" in the IAM guide).
- Unknown: whether a btrfs snapshot of share `servers` needs DSM Snapshot Replication to be installed, or whether
  `synosharesnapshot` alone works. Not tested.
