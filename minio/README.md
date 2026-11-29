# MinIO service accounts

Two MinIO sites run in this lab: minio-1 on dockerserver-1 and minio-2 on dockerserver-2.
Site replication copies users and policies between them. It does not copy root-owned service accounts.

Each site needs its own copy of every service account, with the same keys. If one site lacks an account,
the clients that use it fail on that site:

- Prometheus gets `403 Forbidden` when it scrapes the site.
- Thanos gets `The Access Key Id you provided does not exist in our records`. The `s3.d.lcamaral.com` proxy
  balances requests across both sites. About half of the requests reach the site that lacks the account.

## Files

| File | Content |
| --- | --- |
| `service-accounts.json` | The accounts that must exist, the Vault paths of their keys, and the login test for each |
| `policies/thanos.json` | Policy of the `thanos` account. Read, write and delete in the `thanos` bucket only |
| `policies/metrics.json` | Policy of the `metrics` account. Prometheus metrics and server info only |

The keys are not in this repo. They live in Vault: `secret/homelab/thanos/s3` and
`secret/homelab/minio/metrics_svcacct`. The root login is in `secret/homelab/minio`.

## Use

```bash
scripts/sync-minio-service-accounts.py                  # dry run on both sites. Read-only
scripts/sync-minio-service-accounts.py --check          # exit 1 if a site differs or fails the login test
scripts/sync-minio-service-accounts.py --site m2 --apply
```

The script compares each account with the source file. It also runs a real login test, because MinIO does not
reveal secret keys. The `thanos` account must get HTTP 200 from a signed `HEAD` on the `thanos` bucket.
The `metrics` account must get HTTP 200 from the Prometheus endpoint. It uses the JWT in
`secret/homelab/minio/metrics_jwt`.

## Add or change an account

1. Create the keys in Vault.
2. Add the policy file and an entry in `service-accounts.json`.
3. Open a PR. After the merge, run the script with `--apply` once for each site.

## Known behaviour of MinIO

- MinIO returns the actions and resources of a policy in a random order on each read. The script compares
  policies as sets for this reason.
- While a site's drive is offline, its IAM answers `XMinioIAMNotInitialized`. The script retries reads.
  It retries a write only after MinIO answered with an error. It never resends a write after a timeout.
