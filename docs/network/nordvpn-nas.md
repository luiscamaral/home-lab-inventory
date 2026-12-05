# NordVPN for NAS Download Station

pfSense runs a NordVPN client (NordLynx, which is WireGuard). Internet traffic from the NAS P2P address
`192.168.2.50` (`tnas`) goes through it. Trackers and peers see a NordVPN address, not the home address.

| Part | Value |
| --- | --- |
| Source | `pfsense/nordvpn.yml` |
| Apply | `uv run --no-project --with pyyaml scripts/sync-pfsense-nordvpn.py` (plan), then add `--apply` |
| Secret | macOS Keychain item `nordvpn-access-token`, account `$USER` |
| Tunnel | `tun_wg0`, interface `opt7` (`NORDVPN`), `10.5.0.2/16` |
| Gateway | `NORDVPN_GW` (`10.5.0.1`), monitor `103.86.96.100` |
| Rules | floating trackers `1795580101` (route) and `1795580102` (kill switch) |
| Evidence | `docs/network/evidence/2026-12-05-nas-download-station/`, `docs/network/evidence/2026-12-05-nordvpn-nas/` |

## How it works

1. A floating rule on HOME (`opt2`) matches `NORDVPN_HOSTS` going to anything outside `NORDVPN_BYPASS`.
   It sends the traffic to `NORDVPN_GW`, tags it `NORDVPN_ONLY` and keeps the scavenger limiters.
2. pfSense adds outbound NAT on `tun_wg0` because the interface has a gateway.
3. Kill switch: when the tunnel is down, pfSense drops the gateway from the rule. The packet then routes to a
   WAN. A floating rule on `wan` and `opt1` blocks every packet tagged `NORDVPN_ONLY` there.
4. LAN traffic of the NAS does not change. Private and multicast addresses are in `NORDVPN_BYPASS`.

## Limits

- NordVPN has no port forwarding. Peers cannot connect in, so speed stays close to what it was before.
  Do not add the NAS to the UPnP ACL: it opens ports on the home address only.
- Other internet traffic from `192.168.2.50` also uses the tunnel. That includes DSM updates and cloud backups.
- The NAS uses pfSense DNS. pfSense resolves tracker names over the home WAN. Peers never see that.
- The NAS has no global IPv6 address. If it gets one, add an IPv6 block for it first.

## Set up the access token

The token stays in the Keychain. Nothing in the repo holds it.

1. Sign in at <https://my.nordaccount.com>. Open **Services**, then **NordVPN**.
2. Under **Manual setup**, or **Access token**, choose **Generate new token**. Pick the non-expiring token, or set a
   reminder to renew it.
3. Store it. The command asks for the value, so it does not go into shell history:

   ```bash
   security add-generic-password -U -a "$USER" -s nordvpn-access-token -w
   ```

4. Check that the item exists, without printing the token:

   ```bash
   security find-generic-password -a "$USER" -s nordvpn-access-token >/dev/null && echo stored
   ```

The script reads the token and asks the Nord API for the NordLynx private key. It sends the key to pfSense over
SSH stdin. The key is in pfSense `config.xml`, as for any WireGuard tunnel. It is not printed or saved anywhere else.

## Change the server

1. Run `scripts/sync-pfsense-nordvpn.py --recommend`. It lists P2P WireGuard servers with their public keys.
2. Update `peer` in `pfsense/nordvpn.yml`, open a PR, merge it, and apply from `main`.

## Check

```bash
# Through the tunnel: the org must be NordVPN's provider, not Google Fiber
ssh nas 'curl -s --interface 192.168.2.50 https://ipinfo.io/json'
ssh pfsense 'wg show tun_wg0'
```

## Roll back

- Policy only: set `enable: false` in `pfsense/nordvpn.yml`, merge, apply. The two rules go away. NAS traffic goes
  back to the home WAN. The tunnel stays.
- Everything: restore the pfSense config revision from before the first apply. It is in Diagnostics, Backup &
  Restore, Config History. Then remove the WireGuard package. Revoke the token in the Nord account and delete the Keychain
  item with `security delete-generic-password -a "$USER" -s nordvpn-access-token`.
