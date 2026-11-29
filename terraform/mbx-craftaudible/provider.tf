terraform {
  required_version = ">= 1.5.0"

  required_providers {
    minio = {
      source  = "aminueza/minio"
      version = "~> 3.2"
    }
    vault = {
      source  = "hashicorp/vault"
      version = "~> 5.0"
    }
  }
}

# Separate root with local state, like terraform/lab-buckets: it creates only the build cache of the
# CraftAudible LAB runner, so an apply here cannot touch any other MinIO resource.
#
# Bucket writes through the HTTPS reverse proxies return mangled answers (see lab-buckets/README.md).
# Apply against the S3 API of minio-1 directly, through an SSH tunnel from a LAN host:
#   ssh -N -L 19000:192.168.59.17:9000 dockermaster &
#   TF_VAR_minio_server=127.0.0.1:19000 terraform apply
provider "minio" {
  minio_server   = var.minio_server
  minio_user     = var.minio_user
  minio_password = var.minio_password
  minio_ssl      = false
}

provider "vault" {
  address         = var.vault_addr
  token           = var.vault_token
  skip_tls_verify = true
}
