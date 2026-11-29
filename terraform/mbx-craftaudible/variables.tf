variable "minio_server" {
  description = "MinIO S3 API, host:port, reached directly (see provider.tf)"
  type        = string
  default     = "127.0.0.1:19000"
}

variable "minio_user" {
  description = "MinIO root user (Vault secret/homelab/minio, root_user)"
  type        = string
  sensitive   = true
}

variable "minio_password" {
  description = "MinIO root password (Vault secret/homelab/minio, root_password)"
  type        = string
  sensitive   = true
}

variable "vault_addr" {
  description = "Vault address"
  type        = string
  default     = "http://vault.d.lcamaral.com"
}

variable "vault_token" {
  description = "Vault token"
  type        = string
  sensitive   = true
}
