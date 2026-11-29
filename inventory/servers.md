# 🖥️ Server Inventory

## Physical Servers

### pfSense, Main Router & Gateway

- **Hostname**: `pfsense.admin.lcamaral.com` (short: `pfsense`)
- **Role**: Main router, firewall, DNS resolver, DHCP, ACME CA, HAProxy edge, dual-WAN gateway
- **OS**: pfSense Plus **26.07-RELEASE** (patch applied 2026-09-10; verified 2026-11-10)
- **Kernel**: FreeBSD 16.0-CURRENT (`plus-RELENG_26_07-n256584`)
- **Hardware**:
  - **CPU**: Intel Core i3-N305 (8 cores, Alder Lake-N)
  - **RAM**: 16 GB
  - **Storage**: ZFS pool `pfSense`, 408 GB usable, 5 boot environments
  - **NICs**: 2× 10GbE SFP+ (`ix0`/`ix1`) + 4× 2.5GbE (`igc0`–`igc3`)
  - **Vendor OUI**: `a8:b8:e0` (Netgate), likely Netgate 8200 (unconfirmed)
- **Network Configuration**:
  - **WAN1** (`igc0`): `192.168.28.3/24`, Google Fiber (primary)
  - **WAN2** (`igc1`): `192.168.12.2` + `192.168.12.32/24`, backup ISP
  - **ADMIN** (`igc3`): `192.168.32.33/27`, management subnet
  - **LAN trunk** (`ix0`, 10GbE) carries VLANs:
    - VLAN 10 **HOME**: `192.168.0.0/20` gw `192.168.4.1`
    - VLAN 28 **SRVAN**: `192.168.48.0/20` gw `192.168.48.1` (Docker macvlan)
    - VLAN 105 **GUEST**: `192.168.128.0/24` gw `192.168.128.1`
    - VLAN 205 **IoT**: `192.168.16.0/24` + ULA `fc00:1cd::/64` gw `192.168.16.1`
  - **Dual-WAN failover group**: `WAN1 GoogleFiber Preferred` (tier 1: WAN1, tier 2: WAN2, trigger: downloss)
- **Installed Packages**: Avahi, Cron, LADVD, Nexus, RESTAPI, Service_Watchdog,
  Shellcmd, acme, bandwidthd, haproxy, iperf, nmap, node_exporter,
  pfBlockerNG, sudo
- **Services Hosted**:
  - Unbound DNS resolver + DNS-over-TLS (853) on all VLANs (with DHCP lease integration)
  - ISC `dhcpd` DHCP server
  - HAProxy (LAN TLS edge on `192.168.4.1:443` and `192.168.48.1:443`)
  - ACME/LetsEncrypt issuer for `*.d.lcamaral.com`, `home.lcamaral.com`, `*.home.lcamaral.com`
  - pfBlockerNG (IP + DNS blocklists)
  - `node_exporter` on `192.168.4.1:9100`, Prometheus scrape target
  - NTP server for all LAN VLANs
  - DynDNS → DreamHost (updates `wan1`/`wan2`/`homelab`/`hbbs`/`hbbr`.home.lcamaral.com)
- **Access**: SSH via `ssh pfsense` (key-based, no username / password, port 3220)
- **Web GUI**: `https://pfsense.home.lcamaral.com`
- **REST API**: `https://pfsense.home.lcamaral.com/api/v2` (token from Keychain `pfsense-api-token`)
- **Full reference**: See `docs/network/pfsense.md` and `docs/network/pfsense-api.md`

### Proxmox Hypervisor

Live check: 2026-11-18, 16:59–17:04 UTC. Sources: assessment evidence E1–E12.
See [the full assessment](../docs/operations/2026-11-18-proxmox-assessment.md) for commands, findings, and limits.

- **Hostname**: proxmox
- **OS**: Debian GNU/Linux 13 (trixie)
- **Kernel**: Linux 6.17.13-2-pve
- **Proxmox manager**: 9.1.7, with cached candidate 9.2.28
- **QEMU**: 10.1.2-7
- **Hardware**:
  - **Model**: HP ProLiant DL360p Gen8, BIOS P71 dated 2019-05-24
  - **CPU**: Two Intel Xeon E5-2680 v2 @ 2.80 GHz, 20 cores and 40 threads
  - **RAM**: 256 GiB installed DDR3 ECC, 243.97 GiB visible to the OS
  - **Architecture**: x86_64, two NUMA nodes, no AVX2 in reported flags
- **Network Configuration**:
  - **Management IPs**: 192.168.32.61/27 (vmbr01), 192.168.32.62/27 (vmbr1)
  - **HOME IPs**: 192.168.7.10/20 (vmbr10), 192.168.7.11/20 (vmbr010)
  - **Lab IP**: 192.168.100.1/24 (vmbr0)
  - **Bridges**: vmbr01, vmbr1, vmbr10, vmbr010, vmbr28, vmbr205, vmbr0, vmbr30
  - **10 GbE**: ens1f0 link up at 10 Gb/s, MTU 1500. ens1f1 has no link.
  - **DNS**: 192.168.4.1, 192.168.100.254, 192.168.4.236. Matches `hosts/proxmox/dns.yml`.
- **Storage Configuration**:
  - **RAID**: P420i, SSD RAID5 and HDD RAID5. Logical drives report OK.
  - **Safety warning**: Cache capacitor reports failure. No-battery write cache remains enabled.
  - **local**: About 34 GiB root filesystem, 15 GiB available, `df` reports 56% use
  - **local-lvm**: 42 GiB thin pool, 0% data allocation
  - **thin-pool-ssd**: 1806.67 GiB, 42.87% data allocation, 14.60% metadata use
  - **hdd-pool**: 1117.75 GiB free, no logical volumes
  - **NFS backup/shared exports**: Each reports 6 TiB capacity, 97.62% use, about 146 GiB free
  - **NAS-side check**: `/volume2` reports 25 TiB total and 5.3 TiB free. Export capacity accounting remains unresolved.
  - **LVM warning**: VM 120 and 123 mappings exceed their declared 120 GiB logical-volume sizes.
- **Guests**: Nine VMs, six running. One running LXC, one stopped LXC, one LXC template.
- **Cluster**: Standalone node. No Corosync configuration or HA-managed resources.
- **Backups**: Monday/Thursday snapshots. Latest six VM backups completed. Pi-hole backup failed with permission denied.
- **Monitoring**: Primary Prometheus PVE scrape works. No host node exporter installed.
- **Access**: SSH via `ssh proxmox`. Root/password login defaults remain enabled.
- **Host firewall**: Disabled. Upstream firewall rules were not checked.

### NAS Server

- **Type**: Synology NAS (DS1522+, DSM 7.4.1)
- **Network Interfaces**:
  - `eth0`: 192.168.0.50
  - `bond0.10`: 192.168.1.50 (the NFS address for every client, since 2026-11-29)
  - `eth4.10`: 192.168.2.50 (do not use for NFS: it loses 26 to 36 percent of full-size frames)
- **Hardware**:
  - **CPU**: AMD Ryzen Embedded R1600 / 4 CPUs
  - **RAM**: 7.7 GiB (supports up to 32 GB ECC DDR4)
  - **Kernel**: 4.4.302+
- **Storage**:
  - `/volume2`: 25 TiB total, 5.3 TiB free (79% used, 2026-11-18, evidence E7).
    Historical layout: btrfs on RAID5 (5 HDD), behind a 2x NVMe RAID1 write-back SSD cache.
- **Docker Environment** (Synology Container Manager):
  - **Docker Binary**: `/var/packages/ContainerManager/target/usr/bin/docker`
  - **Docker Version**: 24.0.2 (API 1.43)
  - **Docker Compose**: v2.20.1
  - **Docker Socket**: `/var/run/docker.sock` (group: `docker`)
  - **Docker Root**: `/volume2/@docker`
  - **Storage Driver**: btrfs
  - **containerd**: v1.7.1
- **Portainer Integration**:
  - **Mode**: Edge Agent (outbound WebSocket to Portainer at `ws://192.168.59.2:8000`)
  - **Endpoint ID**: 6 (name: "nas")
  - **Agent Image**: `portainer/agent:2.39.1`
  - **Credentials**: `secret/homelab/portainer-nas-agent` in Vault
  - **Historical access note**: NAS was not directly reachable from dockermaster. Edge Agent reverses the connection.
    This assessment did not recheck that path.
- **Services**:
  - NFS shares for VM storage and backups
  - Docker containers via Portainer Edge (4 active stacks, see `docker-containers.md`)
- **Kernel tuning**: IaC-managed writeback limits, `nas/tuning/sysctl.yml`, applied by
  `scripts/sync-nas-tuning.py` (see `nas/tuning/README.md`)
- **Access**: SSH via `ssh nas`

## Virtual Servers

> **HA topology:** Each VM hosts a slice of the active-active HA setup. See
> `docs/ha-architecture.md` for the full picture.

### dockermaster (VM 120), control plane + edge

- **Hostname**: dockermaster
- **Type**: Virtual Machine on Proxmox (VMID 120)
- **OS**: Ubuntu 24.04 LTS
- **Hardware**:
  - **CPU**: 8 vCPUs, checked 2026-11-18, evidence E3
  - **RAM**: 16256 MiB maximum, checked 2026-11-18, evidence E3
  - **Storage**: 120 GB SSD (shrunk from 196GB → 120GB on 2026-04-12)
- **Network**:
  - **LAN IP**: 192.168.48.44/20
  - **Macvlan gateway**: 192.168.59.1/26 (host alias for `docker-servers-net`)
  - **Macvlan shim MAC**: `02:00:00:00:00:01` (explicit in
    `hosts/dockermaster/etc/systemd/network/10-server-net-shim.netdev`,
    see task #31)
  - **machine-id**: `2bd69dbe597b47edb0bbc1e571c208bf` (the original. ds-1
    and ds-2 were cloned from this host and regenerated theirs on
    2026-04-13)
- **Docker**: 28.3.2, systemd cgroup driver
- **NFS Mounts**:
  - `/nfs/calibre`, Calibre library (legacy mount, served from NAS)
  - `/nfs/dockermaster`, Persistent data, registry, configs
- **Services Hosted** (12 containers):
  - **Edge tier (HA 1/3):** rproxy (`.28`), cloudflare-tunnel-cloudflare-1, reverse-proxy-promtail-1
  - **Auth tier:** keycloak (`.13`, HA 1/2), keycloak-db-0 (`.44`, PG HA primary), homelab-portal (`.18`, HA 1/2)
  - **Backing:** vault (`.25`, raft 1/3), bind-dns-bind9-1 (`.3`), zot registry (`.5`),
    registry:2 legacy (`.16`, cool-off), postfix-relay
  - **Management:** portainer (`.2`), watchtower
- **Access**: SSH via `ssh dockermaster`

### dockerserver-1 (VM 123), primary workloads + HA peers

- **Hostname**: dockerserver-1
- **Type**: Virtual Machine on Proxmox (VMID 123)
- **OS**: Ubuntu 24.04 LTS
- **Hardware**:
  - **CPU**: 10 vCPUs, checked 2026-11-18, evidence E3
  - **RAM**: 24 GiB maximum
  - **Storage**: 120 GiB SSD
- **Network**:
  - **LAN IP**: 192.168.48.45/20
  - **Macvlan**: 192.168.59.33 (host alias in `docker-servers-net`)
  - **Macvlan shim MAC**: `02:00:00:00:00:02` (explicit, reconciled 2026-07-01
    to match live. Repo previously drifted to `:21`, never applied)
  - **machine-id**: `de152d98902944208fb3571dd969c3a9` (regenerated
    2026-04-13. Previously identical to dm's, which caused a shim MAC collision)
- **Docker**: Latest CE, Portainer agent endpoint ID 9
- **NFS Mounts**:
  - `/nfs/dockermaster`, Shared Docker persistent data via NFS
  - `/nfs/calibre`, Calibre library (NAS export added 2026-04-12)
- **Services Hosted** (21 containers):
  - **Edge tier (HA 2/3):** rproxy-2 (`.48`), cloudflare-tunnel-2 (local rproxy bridge)
  - **Auth tier:** keycloak-2 (`.43`, Infinispan peer), keycloak-db-1 (`.54`, PG HA standby), homelab-portal-2 (`.38`)
  - **HA backing:** vault-2 (`.9`, raft 2/3), minio (`.17`, site replication 1/2), twingate-sepia-hornet (`.12`)
  - **Workloads:** calibre (`.7`) + calibre-web (`.6`),
    GitHub-runner-homelab (`.4`), rundeck + postgres-rundeck (`.22`/`.23`)
  - **Monitoring:** Prometheus + node-exporter + snmp-exporter +
    alertmanager + cadvisor (host-published port 9090)
  - **Ancillary:** portainer-agent (`.34`), watchtower
- **Access**: SSH via `ssh dockerserver-1`

### dockerserver-2 (VM 124), workloads + HA peers

- **Hostname**: dockerserver-2
- **Type**: Virtual Machine on Proxmox (VMID 124, cloned from VM 123)
- **OS**: Ubuntu 24.04 LTS
- **Hardware**:
  - **CPU**: 10 vCPUs (checked live 2026-11-21)
  - **RAM**: 48 GiB
  - **Storage**: 120 GiB SSD (local for MinIO site replication)
- **Network**:
  - **LAN IP**: 192.168.48.46/20
  - **Macvlan shim**: 192.168.59.62. The old address .46 collided with otel-collector on dm.
    Moved to the top of the /26 on 2026-07-01.
  - **Macvlan shim MAC**: `02:00:00:00:00:03` (explicit, reconciled 2026-07-01
    to match live. Repo previously drifted to `:2e`, never applied)
  - **machine-id**: `3b8d239a029a4afbb7cb0e562e8b407f` (regenerated
    2026-04-13)
- **Docker**: Latest CE, Portainer agent endpoint ID 13
- **NFS Mounts**:
  - `/nfs/dockermaster`, Shared Docker persistent data via NFS
- **Services Hosted** (9 containers):
  - **Edge tier (HA 3/3):** rproxy-3 (`.49`), cloudflare-tunnel-3 (local rproxy bridge)
  - **HA backing:** vault-3 (`.15`, raft 3/3), minio-2 (`.37`, site replication 2/2, local disk)
  - **Workloads:** twingate-golden-mussel (`.24`), freeswitch (`.40`), rustdesk hbbs (`.10`), rustdesk hbbr (`.11`)
  - **Ancillary:** portainer-agent (`.59`)
- **Access**: SSH via `ssh dockerserver-2`
