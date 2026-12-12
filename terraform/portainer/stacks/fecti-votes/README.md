# fecti-votes

Public page with the project votes of FECTI 2026, category 15
(Desenvolvimento de Tecnologia, Ensino Médio/Técnico):
<https://fecti.cf.lcamaral.com>. JSON: `/votes.json`.

## How it works

- `app.py` reads the FECTI category page and the 28 project pages, and
  renders the HTML table on the server. Python standard library only.
- It keeps the data for 30 s. The first request after that gets the old page
  at once and starts one refresh in the background.
- `Cache-Control: public, max-age=N, s-maxage=N` gives the seconds left until
  the data expires (1 to 30). The Cloudflare cache rule `fecti_votes_30s`
  makes the HTML cacheable and keeps that header. A visitor sees data at most
  about 30 s plus one scrape old. The page reloads itself every 30 s.
- The app never requests the FECTI `/votar/` link, because that casts a vote.

## Where it runs

| Stack | Host | Network |
|---|---|---|
| `fecti-votes` | dockermaster | `rproxy` bridge, alias `fecti-votes` |
| `fecti-votes-2` | dockerserver-1 | same |
| `fecti-votes-3` | dockerserver-2 | same |

Each Nginx rproxy proxies to the copy on its own host by name. The vhost
resolves the name per request (`resolver 127.0.0.11`), so a missing copy gives
a 502 and does not stop Nginx. No `docker-servers-net` IP is used.

Terraform passes `app.py` into the stock `python:3.13-alpine` image. It
goes in as a Compose config, so there is nothing to build. The container runs as `nobody`, read-only,
with no capabilities and 128 MB of memory.

## Change it

Edit `app.py` or `../fecti-votes.yml.tftpl`, then follow rule #1. After the
merge, apply `portainer_stack.fecti_votes` from `main`.

## Remove it

1. `terraform/cloudflare`: delete `cloudflare_dns_record.fecti_cf_tunnel`, the
   `fecti.cf` ingress entry and the `fecti_votes_30s` rule, then apply. If that
   is the only rule, delete the whole `cloudflare_ruleset.cache_settings`.
2. Delete `dockermaster/docker/compose/nginx-rproxy/vhost.d/fecti.cf.lcamaral.com.conf`,
   apply the three rproxy stacks and redeploy them one at a time.
3. Delete `portainer_stack.fecti_votes` and this folder, then apply.
