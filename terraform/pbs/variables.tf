variable "proxmox_endpoint" {
  type        = string
  default     = "https://192.168.7.11:8006/"
  description = "Proxmox VE API endpoint. 192.168.32.32 does not answer on 8006 (checked 2026-12-24)."
}

variable "proxmox_node" {
  type    = string
  default = "proxmox"
}

variable "proxmox_ssh_address" {
  type        = string
  default     = "192.168.7.11"
  description = "Address the provider uses for SSH (snippet upload). Same as `ssh proxmox`."
}

variable "proxmox_ssh_user" {
  type    = string
  default = "lamaral"
}

variable "proxmox_ssh_private_key" {
  type    = string
  default = "~/.ssh/id_ed25519_lamaral"
}

variable "proxmox_token_vault_path" {
  type        = string
  default     = "homelab/proxmox/iac_token"
  description = "Vault KV-v2 path (mount `secret`) with token_id and token_secret."
}

variable "admin_ssh_public_key" {
  type        = string
  default     = "~/.ssh/id_ed25519_lamaral.pub"
  description = "Public key installed for user lamaral on the PBS guest."
}
