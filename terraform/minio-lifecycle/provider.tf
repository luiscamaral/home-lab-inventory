terraform {
  required_version = ">= 1.5.0"

  required_providers {
    minio = {
      source  = "aminueza/minio"
      version = "~> 3.2"
    }
  }
}

# Separate root with local state, like terraform/mbx-craftaudible: it manages only bucket
# lifecycle (ILM) rules, so an apply here cannot touch IAM, OIDC or buckets.
# Site replication copies the lifecycle config to minio-2.
#
# Writes through the HTTPS reverse proxies fail (see lab-buckets/README.md). Apply against
# the S3 API of minio-1 directly, through an SSH tunnel from a LAN host:
#   ssh -N -L 19000:192.168.59.17:9000 dockermaster &
provider "minio" {
  minio_server   = var.minio_server
  minio_user     = var.minio_user
  minio_password = var.minio_password
  minio_ssl      = false
}
