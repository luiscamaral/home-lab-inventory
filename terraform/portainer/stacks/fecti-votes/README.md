# fecti-votes

Page with the project votes of FECTI 2026, category 15
(Desenvolvimento de Tecnologia, Ensino Médio/Técnico). JSON: `/votes.json`.

| URL | Who | Path |
|---|---|---|
| <https://fecti.cf.lcamaral.com> | Anyone | Cloudflare edge (cached 30 s), tunnel `bologna`, rproxy |
| <https://fecti.d.lcamaral.com> | LAN only | pihole multi-A to the three rproxies |

## How it works

- `app.py` reads the FECTI category page and the 28 project pages, and
  renders the HTML table on the server. Python standard library only.
- The category page is slow. On 2026-12-16 it took 20.6–22.4 s. Its project
  list does not change. So the app reads it only every 15 min
  (`LIST_SECONDS`), with a 90 s timeout (`LIST_TIMEOUT`). If that read fails,
  the app keeps the last list. Each refresh reads only the project pages,
  6 at a time. Each takes about 1–2 s, with a 20 s timeout (`PAGE_TIMEOUT`).
- A project page that fails keeps its last count, and the page shows a
  warning. If the whole refresh fails, the app waits before it tries again.
  The wait is 30, 60, then 120 s, and at most 300 s (`BACKOFF_MAX`).
  See `docs/evidence/2026-12-16-fecti-votes-scrape-timeout.md`.
- It keeps the data for 30 s. The first request after that gets the old page
  at once and starts one refresh in the background.
- `Cache-Control: public, max-age=N, s-maxage=N` gives the seconds left until
  the data expires (1 to 30). The Cloudflare cache rule `fecti_votes_30s`
  makes the HTML cacheable and keeps that header. A visitor sees data at most
  about 30 s plus one scrape old. The page reloads itself every 30 s.
- The app never requests the FECTI `/votar/` link, because that casts a vote.

## The "Math" vote button

Project 3440 (`VOTE_PROJECT`) has a green "∑ Math" button.

- The button is a plain link to FECTI's `/votar/3440`, opened in a new tab.
  The visitor votes on FECTI itself, with their own FECTI session. The page
  stays open in the first tab.
- The page cannot see FECTI's HTTP status: FECTI sends no CORS headers, so a
  browser gets an opaque reply. Our server does not cast the vote either,
  because then every click would be a vote from one IP with no session.
- Instead, the page polls `/live/3440` every 2 s for up to 20 s. That endpoint
  re-reads only project 3440's count, at most once per 3 s per app copy.
  While one read runs, other callers get the last count at once.
- A bold green "+1" rises and fades out (2.1 s, 8 steps) only when the count
  went up from the value seen before the click.
- The page reloads itself every 30 s, but waits while a vote check runs.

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
goes in as a Compose config, so there is nothing to build. The container runs as `nobody`, with no
capabilities and 128 MB of memory. It is not read-only: Compose cannot copy a
`configs: content` file into a read-only container.

## Change it

Edit `app.py` or `../fecti-votes.yml.tftpl`, then follow rule #1. After the
merge, apply `portainer_stack.fecti_votes` from `main`.

## Remove it

1. `terraform/cloudflare`: delete `cloudflare_dns_record.fecti_cf_tunnel`, the
   `fecti.cf` ingress entry and the `fecti_votes_30s` rule, then apply. If that
   is the only rule, delete the whole `cloudflare_ruleset.cache_settings`.
2. Delete `dockermaster/docker/compose/nginx-rproxy/vhost.d/fecti.cf.lcamaral.com.conf`,
   apply the three rproxy stacks and redeploy them one at a time.
3. Delete the `fecti.d.lcamaral.com` lines in `pihole/dnsmasq.d/04-d-lcamaral-com.conf`.
   Apply `pihole_2` and `pihole_3`, then run `scripts/sync-host-overrides.py --apply --no-pfsense`.
4. Delete `portainer_stack.fecti_votes` and this folder, then apply.
