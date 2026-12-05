# minio-lifecycle

Lifecycle (ILM) rules for the versioned buckets on the LAB MinIO (Silo) sites.

Site replication needs versioning on every bucket. Without a rule, a delete keeps the old version
and adds a delete marker, so the space never comes back.

| Bucket | Old versions kept | Also |
| --- | --- | --- |
| `thanos` | 1 day | remove expired delete markers |
| `mbx-craftaudible` | 1 day | same |

Other buckets keep their full history on purpose: `tfstate`, `obsidian`, `firmware`, `homelab`.

Site replication does not copy lifecycle rules (`ILM Expiry Replication: false`).
This root writes the same rules to both sites.
Each site's scanner expires its own old versions.

Silo drops `AbortIncompleteMultipartUpload` rules. It removes stale multipart uploads itself after 24 hours.

## Apply

Local state, like `terraform/mbx-craftaudible`. Writes through the HTTPS reverse proxies fail, so reach the
S3 API of each site directly through an SSH tunnel:

```bash
ssh -N -L 19000:192.168.59.17:9000 -L 19001:192.168.59.37:9000 dockermaster &
export VAULT_ADDR="http://vault.d.lcamaral.com"
export VAULT_TOKEN=$(security find-generic-password -w -a lamaral -s vault-root-token)
export TF_VAR_minio_user=$(vault kv get -field=root_user secret/homelab/minio)
export TF_VAR_minio_password=$(vault kv get -field=root_password secret/homelab/minio)
terraform init && terraform plan -state=<repo root>/terraform/minio-lifecycle/terraform.tfstate
```

## Check

```bash
mc ilm rule ls <alias>/thanos              # on both sites
mc admin info <alias>                      # Versions and Delete Markers go down over the next scanner cycles
```

## Remove

`terraform destroy` removes the rules. Versions that already expired do not come back.
