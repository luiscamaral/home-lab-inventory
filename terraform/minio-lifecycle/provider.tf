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
# Site replication does NOT copy lifecycle rules ("ILM Expiry Replication: false"), so each
# site gets its own copy: the default provider is minio-1, the alias "m2" is minio-2.
#
# Writes through the HTTPS reverse proxies fail (see lab-buckets/README.md). Apply against
# the S3 API of each site directly, through SSH tunnels from a LAN host:
#   ssh -N -L 19000:192.168.59.17:9000 -L 19001:192.168.59.37:9000 dockermaster &
provider "minio" {
  minio_server   = var.minio_server
  minio_user     = var.minio_user
  minio_password = var.minio_password
  minio_ssl      = false
}

provider "minio" {
  alias          = "m2"
  minio_server   = var.minio2_server
  minio_user     = var.minio_user
  minio_password = var.minio_password
  minio_ssl      = false
}
