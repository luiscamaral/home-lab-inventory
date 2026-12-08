# NAS Download Station: Transmission bound to 192.168.2.50 (post-hoc), 2026-12-08

Break-glass change. The user approved it in the session: "Don't define the route by apply the transmissiond
targeted binding I requested last only" and "Use nas stored sudo for it". This record is the post-hoc PR.
The NAS has no IaC path for Download Station.

## Why

Download Station asks pfSense for a port mapping (NAT-PMP) for BT port 16891. pfSense refused it:
`No allowed eport for NAT-PMP 16891 TCP->192.168.0.50:16891` (01:04:19, 01:19:57, 01:21:07).
The NAS has three interfaces on HOME `192.168.0.0/20`: `eth0` (.0.50, 1G), `bond0.10` (.1.50), `eth4.10`
(.2.50, 2.5G). `ip route get 192.168.4.1` gives `dev eth0 src 192.168.0.50`. The UPnP ACL allows .1.50 and .2.50.

## What changed (2026-12-08 01:20 MST, via `ssh nas` and `sudo -S`)

1. Download Station 4.1.2-5012 copies `/var/packages/DownloadStation/target/etc/transmissiond/settings.json`
   (the template) over `/var/services/download/transmissiond/settings.json` on every start. A first edit of the
   live file only was lost on start (value back to `0.0.0.0`).
2. Template edited: `bind-address-ipv4` added as `192.168.2.50` (it was not in the template before).
   Backup: `.../target/etc/transmissiond/settings.json.bak-20261208-bind`.
   Backup of the live file: `/var/services/download/transmissiond/settings.json.bak-20261208-bind`.
3. Download Station restarted with `synopkg restart DownloadStation`.
4. No static route was created. DSM's static route list is still empty (checked 01:18:53).

## Result (01:21)

- Live `settings.json`: `bind-address-ipv4 = 192.168.2.50`.
- `transmissiond` (PID 27750, started 01:20:58) listens on `192.168.2.50:16891` (tcp4) and `:::16891` (tcp6).
- The port mapping still fails. pfSense at 01:21:07: `No allowed eport for NAT-PMP 16891 TCP->192.168.0.50:16891`.
  NAT-PMP goes to the gateway, and the kernel picks the source by route (`eth0`). The bind address does not
  change that.
- Each start also logs `/rootDesc.xmlml not found, responding ERROR 404` on pfSense. The Download Station UPnP
  client asks for a bad URL, then falls back to NAT-PMP.

## Limits

- A Download Station package update replaces the template, which removes the binding.
- The template file was rewritten with sorted keys and 4-space indent. The values are unchanged except the new key.

## Rollback

```sh
sudo cp -p /var/packages/DownloadStation/target/etc/transmissiond/settings.json.bak-20261208-bind \
           /var/packages/DownloadStation/target/etc/transmissiond/settings.json
sudo /usr/syno/bin/synopkg restart DownloadStation
```
