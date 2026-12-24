# Proxmox Backup Server (PBS) as VM 140 on the Proxmox host.
#
# Plan and evidence: docs/operations/evidence/2026-12-24-pbs-vm-preflight.md
#
# - Guest OS: Debian 13 generic cloud image (pinned build + SHA-512). Cloud-init installs
#   proxmox-backup-server from the official no-subscription repository (keyring pinned by SHA-256).
# - Datastore "nas": NFS 192.168.1.50:/volume2/servers/pbs. That NAS export already allows the
#   whole server network 192.168.48.0/20 (showmount, 2026-12-24), so the NAS needs no change.
# - Address: 192.168.48.47/20 on vmbr28 (SRVAN). SRVAN has no DHCP server, so cloud-init sets it.
# - Names: pbs.d.lcamaral.com (LAN, via nginx-rproxy) and pbs.cf.lcamaral.com (Cloudflare tunnel).
#
# Rollback: terraform destroy here (removes the VM, the snippet and the Vault secret). The backup
# chunks on the NAS stay in /volume2/servers/pbs until deleted by hand.

locals {
  vm_id   = 140
  vm_ip   = "192.168.48.47"
  vm_cidr = "${local.vm_ip}/20"
  vm_gw   = "192.168.48.1"
  # Same resolvers as dockermaster ens19 (pfSense, pihole-2, pihole-1).
  vm_dns = ["192.168.48.1", "192.168.59.50", "192.168.100.254"]
  # Proxmox OUI bc:24:11. Fixed so the address can be reserved and audited by MAC.
  vm_mac = "BC:24:11:48:00:47"

  nas_address = "192.168.1.50"
  nas_export  = "/volume2/servers"

  debian_build  = "20261217-2695"
  debian_image  = "debian-13-genericcloud-amd64-${local.debian_build}.qcow2"
  debian_sha512 = "95353a3ba8480eb3560ccbb6cff82738d9d0fb066cc30fff9ce8d6978468f8cb82d5b935b8f150d3f481f33dba62be6b2236e7a79111e33569762269867a2e42"

  # sha256 of https://enterprise.proxmox.com/debian/proxmox-archive-keyring-trixie.gpg.
  # Matches /usr/share/keyrings/proxmox-archive-keyring.gpg on the Proxmox host (2026-12-24).
  proxmox_keyring_sha256 = "136673be77aba35dcce385b28737689ad64fd785a797e57897589aed08db6e45"
}

data "vault_kv_secret_v2" "proxmox_token" {
  mount = "secret"
  name  = var.proxmox_token_vault_path
}

# root@pam password for the PBS web UI. Only the bcrypt hash goes into cloud-init.
resource "random_password" "pbs_root" {
  length  = 32
  special = false
}

resource "vault_kv_secret_v2" "pbs" {
  mount = "secret"
  name  = "homelab/pbs"
  data_json = jsonencode({
    username = "root@pam"
    password = random_password.pbs_root.result
    url      = "https://pbs.d.lcamaral.com"
    ip       = local.vm_ip
  })
}

resource "proxmox_download_file" "debian" {
  content_type       = "import"
  datastore_id       = "pve-servers-shared"
  node_name          = var.proxmox_node
  url                = "https://cloud.debian.org/images/cloud/trixie/${local.debian_build}/${local.debian_image}"
  file_name          = local.debian_image
  checksum           = local.debian_sha512
  checksum_algorithm = "sha512"
  overwrite          = false
}

resource "proxmox_virtual_environment_file" "cloud_init" {
  content_type = "snippets"
  datastore_id = "pve-servers-shared"
  node_name    = var.proxmox_node

  source_raw {
    file_name = "pbs-user-data.yaml"
    data = templatefile("${path.module}/cloud-init.yaml.tftpl", {
      ssh_public_key         = trimspace(file(pathexpand(var.admin_ssh_public_key)))
      root_password_hash     = random_password.pbs_root.bcrypt_hash
      proxmox_keyring_sha256 = local.proxmox_keyring_sha256
      nas_address            = local.nas_address
      nas_export             = local.nas_export
    })
  }
}

resource "proxmox_virtual_environment_vm" "pbs" {
  name        = "pbs"
  description = "Proxmox Backup Server. Managed by terraform/pbs."
  node_name   = var.proxmox_node
  vm_id       = local.vm_id
  tags        = ["backup", "pbs", "terraform"]

  on_boot         = true
  started         = true
  stop_on_destroy = true

  agent {
    enabled = true
  }

  cpu {
    cores = 4
    type  = "host"
  }

  memory {
    dedicated = 8192
  }

  operating_system {
    type = "l26"
  }

  scsi_hardware = "virtio-scsi-single"

  disk {
    datastore_id = "thin-pool-ssd"
    import_from  = proxmox_download_file.debian.id
    interface    = "scsi0"
    size         = 32
    iothread     = true
    discard      = "on"
    ssd          = true
    file_format  = "raw"
  }

  network_device {
    bridge      = "vmbr28"
    mac_address = local.vm_mac
    model       = "virtio"
  }

  serial_device {}

  initialization {
    datastore_id = "thin-pool-ssd"

    ip_config {
      ipv4 {
        address = local.vm_cidr
        gateway = local.vm_gw
      }
    }

    dns {
      domain  = "d.lcamaral.com"
      servers = local.vm_dns
    }

    user_data_file_id = proxmox_virtual_environment_file.cloud_init.id
  }

  lifecycle {
    # Cloud-init runs once, at first boot. A later template edit must not rebuild the server,
    # and a new Debian image is only for new installs. Change these on purpose with -replace.
    ignore_changes = [
      initialization[0].user_data_file_id,
      disk[0].import_from,
    ]
  }
}

output "pbs_url" {
  value = "https://${local.vm_ip}:8007"
}
