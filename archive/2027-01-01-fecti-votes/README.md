# FECTI 2026 vote board (retired 2027-01-01)

A public page that showed the vote counts of the FECTI 2026 science fair, category 15
("Desenvolvimento de Tecnologia - Ensino Médio/Técnico", 28 projects). The data came from
`https://fecti.cecierj.edu.br/mostra/2026`, read with plain GETs and rendered on the server.

- Ran from 2026-12-12 to 2027-01-01.
- Retired because the fair is over. On 2027-01-01 FECTI showed 0 votes for every project.
- Last live code: tag `archive/fecti-votes` (commit `6efd1e5`).

## What was live

| Part | Where | Repo source before retirement |
| --- | --- | --- |
| Public name `fecti.cf.lcamaral.com` | Cloudflare DNS CNAME to tunnel `bologna` | `terraform/cloudflare/main.tf` (`cloudflare_dns_record.fecti_cf_tunnel`) |
| Tunnel route | Tunnel `bologna` ingress, to `https://nginx-rproxy:443` | same file, `cloudflare_zero_trust_tunnel_cloudflared_config.bologna` |
| Edge cache, 30 s: **never live** | Zone ruleset `cache_settings`, rule `fecti_votes_30s`. Create failed with 403 (token lacks cache rule rights); not in Terraform state | same file, `cloudflare_ruleset.cache_settings` |
| LAN name `fecti.d.lcamaral.com` | pihole multi-A to the rproxies `.28`, `.48`, `.49` | `pihole/dnsmasq.d/04-d-lcamaral-com.conf` |
| Nginx vhost | 3 rproxies | `dockermaster/docker/compose/nginx-rproxy/vhost.d/fecti.cf.lcamaral.com.conf` |
| Blackbox probe | Prometheus, built from `vhost.d/` | automatic |
| App | Stacks `fecti-votes` (dockermaster), `-2` (dockerserver-1), `-3` (dockerserver-2) | `terraform/portainer/stacks.tf`, `stacks/fecti-votes.yml.tftpl`, `stacks/fecti-votes/app.py` |

## Folder contents

| Path | What it is |
| --- | --- |
| `source/` | The retired files at their original repo paths. `.txt` files are blocks cut from shared files. |
| `evidence/` | Build evidence (2026-12-12) and the scrape timeout root cause (2026-12-16) |
| `prototype/` | The first local version from `~/dev/AI/fecti-votes` (script, htmx page, request file, votes of 2026-12-12) |
| `final-snapshot/` | The page and `/live/3440` as served just before shutdown |
| `AGENTS.md`, `MEMORY.md` | AI instructions and memory |

`prototype/votes.*` hold the last real counts in this archive (2026-12-12 23:41 local time).

## Pull requests

- #260 app and LAN name, #261 drop `read_only`, #262 public name on Cloudflare, #263 apply evidence
- #264 "Math" vote button, #265 warm cache at boot, #272 scrape timeout fix
- Retirement: the PR that added this folder

## Restore

See `../README.md`. In short: move `source/` back, re-add the `.txt` blocks, plan, PR, merge, apply
from `main`. The Cloudflare parts need fresh acceptance under the golden rule.
