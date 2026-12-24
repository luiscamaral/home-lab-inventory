# Proxmox Backup Server (`terraform/pbs`)

This root runs Proxmox Backup Server (PBS) as VM 140 on the Proxmox host.

| Item | Value |
| --- | --- |
| VM | 140 `pbs`, 4 vCPU, 8 GiB RAM, 32 GiB disk on `thin-pool-ssd` |
| Network | `vmbr28` (SRVAN), static `192.168.48.47/20`, gateway `192.168.48.1` |
| OS | Debian 13 generic cloud image, pinned build and SHA-512 |
| PBS | `proxmox-backup-server` from the `pbs-no-subscription` repository |
| Datastore | `nas` on NFS `192.168.1.50:/volume2/servers/pbs`, mounted at `/mnt/datastore/nas` |
| Retention | Prune job `nas-prune`: 7 daily, 4 weekly, 3 monthly. Verify job `nas-verify`: weekly |
| Web UI | `https://pbs.d.lcamaral.com` (LAN), `https://pbs.cf.lcamaral.com` (tunnel) |
| Login | `root@pam`. Password in Vault `secret/homelab/pbs` |
| SSH | `ssh lamaral@192.168.48.47` with `~/.ssh/id_ed25519_lamaral`. No root SSH |

Backup clients use `192.168.48.47:8007` directly. They do not go through the proxy or the tunnel.

## How it is built

1. The provider downloads the Debian image to `pve-servers-shared` (content type `import`).
2. The provider uploads the cloud-init file `pbs-user-data.yaml` to `pve-servers-shared` snippets.
   This step uses SSH as `lamaral`, with `sudo`, because the host has no root SSH.
3. It creates the VM. Cloud-init then runs once:
   - It installs PBS (`/usr/local/sbin/pbs-install.sh`). The script checks the Proxmox keyring by SHA-256.
   - It creates the `pbs` folder on the NAS export, mounts it, and creates the datastore and jobs
     (`/usr/local/sbin/pbs-datastore-setup.sh`).

Both scripts are safe to run again on the guest.

Cloud-init runs only at first boot. Terraform ignores later edits of the template and the image.
To rebuild the guest from scratch, run `terraform apply -replace=proxmox_virtual_environment_vm.pbs`.
The datastore on the NAS survives a rebuild.

## Apply

```bash
export VAULT_ADDR=http://192.168.59.25:8200
export VAULT_TOKEN=$(security find-generic-password -s vault-root-token -w)
terraform init
terraform plan -out=tfplan
terraform apply tfplan
```

State is local (`terraform.tfstate`, not in git). Back it up before an apply.

## Check

```bash
ssh lamaral@192.168.48.47 'cloud-init status --long; sudo proxmox-backup-manager datastore list'
curl -sk -o /dev/null -w '%{http_code}\n' https://192.168.48.47:8007/
```

## Rollback

Run `terraform destroy` here. It removes the VM, the snippet, the image and the Vault secret.
Backup data on the NAS stays in `/volume2/servers/pbs` until you delete it by hand.
