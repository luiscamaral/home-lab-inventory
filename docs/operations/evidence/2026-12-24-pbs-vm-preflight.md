# Proxmox Backup Server VM: preflight evidence

- Collected: 2026-12-24T01:30Z to 01:33Z (live, read only)
- Source: `ssh proxmox` (sudo via askpass), `ssh nas`, Vault `http://192.168.59.25:8200`
- Scope: Proxmox host capacity, storage, bridges, guest list, backup job. NAS volume space.
  Vault metadata of the Proxmox API token. No change was made.
- Not checked: PBS ISO or apt repository versions, pfSense DHCP and DNS for a new address,
  token privileges of `terraform@pve!labiac`.

## Proxmox host

Command: `pveversion; qm list; pct list; pvesm status; free -g; nproc; cat /etc/pve/jobs.cfg`

- `pve-manager/9.2.32`, kernel `7.0.14-30-pve`. 40 CPUs, 243 GiB RAM, 152 GiB available.
- VM IDs in use: 100, 101, 111, 120, 121, 122, 123, 124, 130. CT IDs: 9000, 10000, 10020.
  No guest named PBS exists.

| Storage | Type | Total | Available |
| --- | --- | --- | --- |
| thin-pool-ssd | lvmthin | 1.76 TiB | 1.01 TiB |
| hdd-pool | lvm | 1.09 TiB | 1.09 TiB (unused) |
| local-lvm | lvmthin | 42 GiB | 42 GiB |
| pve-backups | nfs (192.168.1.50:/volume2/shared/80.Backups/pve) | 6 TiB quota | 0.96 TiB (84% used) |
| pve-servers-shared | nfs (192.168.1.50:/volume2/shared/servers) | same volume | same |

`pvesm status` also warned that thin volumes `vm-120-disk-2` and `vm-123-disk-0` map more than their size.

Bridges with an address on the host: `vmbr01` 192.168.32.61/27 (eno1), `vmbr1` 192.168.32.62/27 (vlan1),
`vmbr10` 192.168.7.10/20 (vlan10), `vmbr010` 192.168.7.11/20, `vmbr0` 192.168.100.1/24 (no ports).
No address: `vmbr28`, `vmbr205`, `vmbr30`.

## Current backup job

`/etc/pve/jobs.cfg`, job `backup-9ce15dc0-ddc7`: vzdump, mon and thu 00:00, zstd, snapshot mode,
storage `pve-backups`, keep-daily=1 keep-weekly=1, guests 122,121,120,124,123,100,10000.
The 2026-11-18 evidence (`2026-11-18-proxmox/05-backup-storage-followup.txt`) shows the LXC 10000
backup failing with `Permission denied` on the NFS dump folder.

## NAS

Command: `df -h /volume2` -> 25T size, 22T used, 2.9T available (89%).

## Vault

`vault kv metadata get secret/homelab/proxmox/iac_token` -> version 1, updated 2026-06-16T22:34:40Z.
`secret/homelab/proxmox` holds `api_token` and `iac_token`. Values were not read.

## Current backup results (live, 2026-12-24T05:12Z)

Commands (on `proxmox`, sudo): `pvesh get /nodes/proxmox/tasks --typefilter vzdump --limit 12`,
`pvesm list pve-backups --content backup`, `du -sh /mnt/pve/pve-backups/dump`.

- Task history: every run from 2026-11-23 to 2026-12-21 ended `OK` (10 runs).
  2026-11-22 06:46 `broken pipe`; 2026-11-19 `job errors`.
- Archives kept for the 7 scheduled guests: two runs, 2026-12-17 and 2026-12-21.
  The 2026-12-21 run wrote about 199 GB (decimal), from 00:00 local to after 01:09 local.
  Largest: VM 120 47.6 GB, VM 123 42.5 GB, VM 124 42.0 GB.
- Older one-off archives still on the share: VMs 10001, 110, 111, 240, 241 (2025-11-15) and 101 (2025-03-24).
- `dump` folder total: 429G.
- Not checked: whether the NAS copies `80.Backups/pve` anywhere else (Hyper Backup, cloud, USB).
  Not checked: a test restore.

## Design checks (live, 2026-12-24T05:30Z to 06:30Z, read only)

- NAS exports, `showmount -e 192.168.1.50` from proxmox: `/volume2/servers` allows `192.168.48.0/20`.
  The PBS VM at 192.168.48.47 can mount it with no NAS change. `/volume2/servers` holds `dockermaster` and `vault`.
- pfSense `dhcpd/opt3` (SRVAN): `enable` is empty (DHCP off). Static maps hold .40, .42, .44, .45, .46, .54.
  ARP on `ix0.28` and a ping from dockermaster showed no host on 192.168.48.47 to .52.
- `pfsense` 192.168.48.1 resolves `download.proxmox.com`, and it forwards `d.lcamaral.com` to pihole
  (`dig @192.168.48.1 kolibri.d.lcamaral.com` returns the three rproxy addresses).
- Proxmox API: `https://192.168.7.11:8006` answers; `https://192.168.32.32:8006` does not.
  Token `iac_token` lists storages; `pve-servers-shared` allows `import` and `snippets`.
- `lamaral` on proxmox has `(ALL) NOPASSWD: ALL`, so the bpg provider can upload snippets with `sudo`.
- PBS repository `trixie/pbs-no-subscription`: `proxmox-backup-server` 4.2.9-1. Recommends include
  `ifupdown2` and `zfsutils-linux`, so the install uses `--no-install-recommends`.
- Keyring `proxmox-archive-keyring-trixie.gpg` sha256 `136673be...6e45` equals the host's copy.
- Debian image `20261217-2695` sha512 from the official `SHA512SUMS`.

## Plans on branch feat/pbs-vm (state from the main checkout, -lock=false)

- `terraform/pbs`: 5 to add (image, snippet, VM, random password, Vault secret).
- `terraform/cloudflare`, full plan: 2 add, 1 change. `cloudflare_ruleset.cache_settings` is drift that
  is already on `main` and not applied. Apply with `-target=cloudflare_dns_record.pbs_cf_tunnel
  -target=cloudflare_zero_trust_tunnel_cloudflared_config.bologna` (1 add, 1 change).
- `terraform/portainer`: 9 to change. On clean `origin/main` the plan shows 2 (`alertmanager_1`, `freeswitch`),
  so those are drift. This PR adds `pihole_2`, `pihole_3`, `prometheus`, `prometheus_2` (blackbox target list
  from vhost.d), `reverse_proxy`, `reverse_proxy_2`, `reverse_proxy_3`.
- `scripts/sync-host-overrides.py` dry run: pihole-1 `04-d-lcamaral-com.conf` would update. pfSense shows
  `+ postfix-relay.d.lcamaral.com`, which is drift and not part of this PR, so apply with `--no-pfsense`.
