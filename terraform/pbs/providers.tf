terraform {
  required_version = ">= 1.5.0"

  required_providers {
    proxmox = {
      source  = "bpg/proxmox"
      version = "~> 0.109"
    }
    vault = {
      source  = "hashicorp/vault"
      version = "~> 4.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # Local state, like the other small roots (see terraform/README.md). Back it up before an apply.
}

# The API token is terraform@pve!labiac, read from Vault (same token as terraform/kubernetes).
# SSH is needed only to upload the cloud-init snippet. The host has no root SSH, so the provider
# logs in as lamaral and runs its writes through `sudo` (lamaral has passwordless sudo on proxmox).
provider "proxmox" {
  endpoint  = var.proxmox_endpoint
  insecure  = true
  api_token = "${data.vault_kv_secret_v2.proxmox_token.data["token_id"]}=${data.vault_kv_secret_v2.proxmox_token.data["token_secret"]}"

  ssh {
    username    = var.proxmox_ssh_user
    private_key = file(pathexpand(var.proxmox_ssh_private_key))

    node {
      name    = var.proxmox_node
      address = var.proxmox_ssh_address
    }
  }
}

# Reads VAULT_ADDR and VAULT_TOKEN from the environment (Keychain bootstrap; see terraform/README.md).
provider "vault" {}
