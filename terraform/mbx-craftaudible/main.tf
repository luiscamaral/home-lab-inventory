# Build cache of the CraftAudible LAB runner (tbiot2/CraftAudible, stack github-runner-craftaudible).
# Accepted by the user on 2026-11-28 under the golden rule:
# docs/operations/evidence/2026-11-29-cloud-resource-mbx-craftaudible.md
#
# Delete: terraform destroy here. The bucket has force_destroy = false, so empty it first:
#   mc rb --force <alias>/mbx-craftaudible

resource "minio_s3_bucket" "mbx_craftaudible" {
  bucket        = "mbx-craftaudible"
  acl           = "private"
  force_destroy = false
}

# The runner's own MinIO user. It reaches this bucket and nothing else.
resource "minio_iam_policy" "craftaudible_ci" {
  name = "craftaudible-ci-mbx"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:ListBucket", "s3:GetBucketLocation", "s3:ListBucketMultipartUploads"]
        Resource = ["arn:aws:s3:::${minio_s3_bucket.mbx_craftaudible.bucket}"]
      },
      {
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:PutObject",
          "s3:DeleteObject",
          "s3:AbortMultipartUpload",
          "s3:ListMultipartUploadParts",
        ]
        Resource = ["arn:aws:s3:::${minio_s3_bucket.mbx_craftaudible.bucket}/*"]
      },
    ]
  })
}

resource "minio_iam_user" "craftaudible_ci" {
  name = "craftaudible-ci"
}

resource "minio_iam_user_policy_attachment" "craftaudible_ci" {
  user_name   = minio_iam_user.craftaudible_ci.id
  policy_name = minio_iam_policy.craftaudible_ci.id
}

# The access key goes to Vault. terraform/portainer reads it for the runner stack.
resource "vault_kv_secret_v2" "mbx_craftaudible" {
  mount = "secret"
  name  = "homelab/mbx-craftaudible"
  data_json = jsonencode({
    access_key = minio_iam_user.craftaudible_ci.id
    secret_key = minio_iam_user.craftaudible_ci.secret
    bucket     = minio_s3_bucket.mbx_craftaudible.bucket
    endpoint   = "http://192.168.59.17:9000"
  })
}
