# Cloud resource acceptance: MinIO build cache for the CraftAudible runner

Recorded 2026-11-29 (2026-11-28 MST evening) by the CI/CD agent of CraftAudible (`ca-cicd`), under section 0
of `.claude/operating-rules.md`.

## Request

The user asked for a shared Cargo build cache (mbx) for the LAB runner of `tbiot2/CraftAudible`, stored in
the LAB MinIO.

## What the agent asked (2026-11-28, about 21:25 MST)

> Golden rule (inventory rules, section 0): item 2 needs new resources in your LAB MinIO. Do you accept
> exactly these? (a) bucket `mbx-craftaudible` on the LAB MinIO (minio-1, data on NFS, replicated to
> minio-2); (b) MinIO user `craftaudible-ci` with a policy that reaches only that bucket; (c) its access
> key, stored in Vault `secret/homelab/mbx-craftaudible`. Cost: free, self-hosted, it uses NAS space
> (capped by mbx gc). Delete: remove the user and run `mc rb --force <alias>/mbx-craftaudible`.

## The user's exact answer

> Yes, create these three

## Billing

Free. MinIO runs on the homelab's own hosts (`minio-minio-1` on dockerserver-1, data on the NAS over NFS;
`minio-2` on dockerserver-2). No cloud provider and no paid service is involved.

## Resources

| Resource | Where | Created by |
| --- | --- | --- |
| Bucket `mbx-craftaudible` | LAB MinIO | `terraform/mbx-craftaudible` |
| User `craftaudible-ci` and policy `craftaudible-ci-mbx` (this bucket only) | LAB MinIO | `terraform/mbx-craftaudible` |
| Access key, at `secret/homelab/mbx-craftaudible` | Vault | `terraform/mbx-craftaudible` |

## How to delete

1. Empty the bucket: `mc rb --force <alias>/mbx-craftaudible`.
2. `terraform destroy` in `terraform/mbx-craftaudible` (removes the user, the policy and the Vault secret).
