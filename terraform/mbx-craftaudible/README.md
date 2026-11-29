# mbx-craftaudible

The build cache of the CraftAudible LAB runner (`github-runner-craftaudible` on dockerserver-1).

- Bucket `mbx-craftaudible` on the LAB MinIO (minio-1, replicated to minio-2).
- MinIO user `craftaudible-ci`, with policy `craftaudible-ci-mbx` that reaches only this bucket.
- Its access key in Vault: `secret/homelab/mbx-craftaudible` (`access_key`, `secret_key`, `bucket`,
  `endpoint`).

The user accepted these three resources on 2026-11-28 under the golden rule. The record is
`docs/operations/evidence/2026-11-29-cloud-resource-mbx-craftaudible.md`.

## Apply

Local state, like `terraform/lab-buckets`. Writes through the HTTPS reverse proxies fail, so reach the
S3 API of minio-1 directly through an SSH tunnel:

```bash
ssh -N -L 19000:192.168.59.17:9000 dockermaster &
export VAULT_ADDR="http://vault.d.lcamaral.com"
export VAULT_TOKEN=$(security find-generic-password -w -a lamaral -s vault-root-token)
export TF_VAR_vault_token=$VAULT_TOKEN
export TF_VAR_minio_user=$(vault kv get -field=root_user secret/homelab/minio)
export TF_VAR_minio_password=$(vault kv get -field=root_password secret/homelab/minio)
terraform init && terraform plan && terraform apply
```

## Delete

Empty the bucket (`mc rb --force <alias>/mbx-craftaudible`), then `terraform destroy`.
