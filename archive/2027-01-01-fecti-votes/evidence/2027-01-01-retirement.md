# FECTI vote board retirement: evidence

Collected 2027-01-01 by the pi agent `inv-pfsense-cert-error`, from the Mac (LAN).
The user asked on 2027-01-01: "retire fecti.cf", with an archive folder that keeps the AI
instructions and memory.

## Live state before the change (22:38 UTC)

- `docker ps`: `fecti-votes` (dockermaster) up 13 days, `fecti-votes-2` (dockerserver-1) up 8 days,
  `fecti-votes-3` (dockerserver-2) up 13 days, all healthy.
- `https://fecti.cf.lcamaral.com/` 200, `https://fecti.d.lcamaral.com/` 200.
- `fecti.d` resolves to `.28`, `.49`, `.48`. `fecti.cf` resolves to Cloudflare.
- 23:08 UTC: the page showed 28 projects and 0 votes each; `/live/3440` returned `votes: null`.
  Saved in `../final-snapshot/`.

## Plans from the branch (read-only)

- `terraform/cloudflare`: 1 to destroy (`cloudflare_dns_record.fecti_cf_tunnel`),
  1 to change (`cloudflare_zero_trust_tunnel_cloudflared_config.bologna`, route removed).
  `cloudflare_ruleset.cache_settings` is not in the state, so removing it changes nothing live.
  A full plan also fails in the DreamHost provider (`failed to list DNS records`, legacy API retired).
  The apply uses `-target` on the two resources.
- `terraform/portainer`: 3 to destroy (`portainer_stack.fecti_votes[*]`), 5 to change for this PR
  (`reverse_proxy`, `reverse_proxy_2`, `reverse_proxy_3`, `pihole_2`, `pihole_3`).
  `alertmanager_1` and `freeswitch` also show changes. A plan from clean `origin/main` shows the same two,
  so they are older drift and are left out with `-target`.
- `scripts/sync-host-overrides.py --no-pfsense`: pihole-1 LXC `04-d-lcamaral-com.conf` would update.
- Blackbox probes: no change. `*.cf.lcamaral.com` vhosts are filtered out of the probe list.

## Apply order (from merged main)

1. Cloudflare: targets above.
2. Rproxies: apply the three stacks, then redeploy one at a time with `scripts/portainer-redeploy.py`.
3. LAN DNS: apply `pihole_2`, `pihole_3`, then `sync-host-overrides.py --apply --no-pfsense`.
4. App: destroy `portainer_stack.fecti_votes`.
