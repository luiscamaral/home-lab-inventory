# fecti.cf.lcamaral.com FECTI vote board: pre-change evidence

Collected 2026-12-12 20:40–20:52 UTC by the pi agent `inv-fecti-votes-page`,
from the Mac (LAN), worktree `.worktrees/fecti-votes-page`, branch
`feat/fecti-votes-page`.

## Request

User, 2026-12-12 (exact words): "Use our infra project, from
`~/SynDrive/05.Code/Dev/lamaral/home/inventory` and it's herdr session. Open a
herdr space there and use that space to create a page exposed on cloudfront
using 'cf', that renders server side and cache for 30 secs between refreshes."
Then: "I've moved the 'pi' session to inside herdr session now. Please proceed
and do."

"cf" is read as the repo's `*.cf.lcamaral.com` (Cloudflare tunnel `bologna`),
not AWS CloudFront.

## Golden rule: new cloud resources and acceptance

| Resource | Provider / account | Cost | Delete |
|---|---|---|---|
| DNS CNAME `fecti.cf.lcamaral.com` (proxied) | Cloudflare, zone `lcamaral.com` (`d91929b4…`), Free plan | $0 | remove `cloudflare_dns_record.fecti_cf_tunnel`, apply |
| Tunnel `bologna` ingress entry `fecti.cf.lcamaral.com` | Cloudflare Zero Trust, same account | $0 | remove the entry, apply |
| Zone ruleset `http_request_cache_settings`, rule `fecti_votes_30s` | Cloudflare, same zone | $0 (Free plan includes 10 cache rules) | remove `cloudflare_ruleset.cache_settings`, apply |

Acceptance status: **ACCEPTED** at 2026-12-12T21:39:54Z. User's exact words: "yes to the
Cloudflare DNS record fecti.cf.lcamaral.com, the bologna tunnel ingress entry,
and the cache rule fecti_votes_30s". Billing check: all three are on the
Cloudflare Free plan, $0. The Free plan includes 10 cache rules, and the zone
had none (read-only API call above).

Earlier status, kept for the record: **PENDING.** "Please proceed and do" approves the wider
task, which the golden rule says does not count. On 2026-12-12 20:52 UTC nothing
in Cloudflare was created. The PR must not be applied until the user says yes to these
three named resources. Record the user's exact words and time here when they do.

## Checks

### Zone rulesets (read-only API call, 20:5x UTC)

`GET /zones/d91929b4…/rulesets` returned only managed rulesets.
They are
`http_request_sanitize`, `http_response_firewall_custom`,
`http_request_firewall_managed` and `ddos_l7`. No zone `http_request_cache_settings`
ruleset exists, so creating one will not conflict.

### Terraform plans (read-only, `-lock=false`, state from the main checkout)

- `terraform/cloudflare`: 2 to add (`fecti_cf_tunnel`, `cache_settings`),
  1 to change (`bologna` tunnel config). One ingress entry goes in before
  `bologna.lcamaral.com`. The later entries move down one place. Their content stays the same.
  The DreamHost refresh of `dreamhost_dns_record.cf_wildcard` failed with
  `invalid character '<'` (an HTML reply from the DreamHost API). Not related.
  Apply this root with `-target` for the three resources.
- `terraform/portainer` (targets `fecti_votes`, `reverse_proxy{,_2,_3}`):
  3 to add, 3 to change, 0 to destroy. The rproxy changes only add lines:
  51 added, 0 removed per stack (the `vhost_fecti_cf_lcamaral_com_conf` config).
  No drift in those stacks.

### rproxy hosts (read-only `ssh … docker`)

- `rproxy` bridge network exists on dockermaster, dockerserver-1, dockerserver-2.
- `rproxy`, `rproxy-2`, `rproxy-3` all use `nameserver 127.0.0.11` (Docker DNS),
  which the vhost's runtime `resolver` needs.
- The `docker-servers-net` pool `192.168.59.0/26` has no free address.
  The last unlisted ones (.33, .34, .36, .53, .59–.62) all answer ping.
  So the app uses the `rproxy` bridge instead.

### Local tests (Rancher Desktop, not the homelab)

- `app.py` on the Mac: first request 15 s (28 pages), then served from memory.
  After 30 s a request returned in 3 ms with the old data and started a
  background refresh. Cache-Control showed `max-age=29…1`.
- Container `python:3.13-alpine` ran with `--user 65534 --read-only --cap-drop ALL`.
  Behind `nginx:1.29` with the new vhost: GET 200, POST 403, HTTP to HTTPS 301.
- Nginx started with no app container present. The upstream name is resolved
  per request, so a missing app gives a 502, not a failed Nginx start.
- Not tested locally: name resolution through `127.0.0.11` (nerdctl has no
  Docker DNS). The live check above shows the rproxies use it.

## LAN name `fecti.d.lcamaral.com` (added 21:10 UTC)

User, 2026-12-12 (exact words): "Can you make it work from my local network also? Is it up now?"

- Live check at 21:06 UTC: `https://fecti.cf.lcamaral.com/` and
  `https://fecti.d.lcamaral.com/` both failed (HTTP 000). Nothing is deployed.
  `fecti.cf` already resolves to Cloudflare through the DreamHost wildcard.
  `fecti.d` does not resolve.
- Change: three `address=` lines in `pihole/dnsmasq.d/04-d-lcamaral-com.conf`
  (rproxies .28, .48, .49, like `karma.d`), and a second vhost server block
  with the `d.lcamaral.com` certificate. LAN only, no cloud resource.
- `nginx -t` with both server blocks: ok.
- Plan (portainer, targets add `pihole_2`, `pihole_3`): 3 to add, 5 to change.
  pihole stacks +5 lines, 0 removed. rproxy stacks +85 lines, 0 removed.
- `scripts/sync-host-overrides.py` dry run: pihole-1 LXC
  `04-d-lcamaral-com.conf` would update. It also shows unrelated pfSense drift:
  `+ postfix-relay.d.lcamaral.com -> 192.168.59.14`. Apply with `--no-pfsense`.

## Split (21:20 UTC)

User, 2026-12-12 (exact words): "Please deploy and make it available asap"

This does not name the three Cloudflare resources, so it does not meet the
golden rule. The Cloudflare changes moved to a separate PR that waits for
named acceptance. This PR deploys only the app, the rproxy vhost and the
LAN name `fecti.d.lcamaral.com`. None of them is a cloud resource.

## Not checked

- Cloudflare edge caching behaviour (needs the apply).
- Portainer deploy of Compose `configs.content` for this stack (the same
  feature already works for the rproxy and pihole stacks).

## Apply 1 (PR #260, 21:26 UTC): app stacks failed

From a clean detached checkout of `10e7146` (`.worktrees/apply-pr260`), state
backup `terraform.tfstate.pre-apply-main-pr260-1797110807`.

- `terraform apply -target=portainer_stack.fecti_votes`: 3 stacks created in
  Portainer (ids 179, 180, 181). Terraform then got `409 Stack deployment is
  already in progress` and marked all three tainted.
- Portainer API `DeploymentStatus` for each stack: `compose up operation
  failed: cannot create config "fecti-votes_app_py" in read-only service
  fecti-votes: file is the sole supported option`.
- Live: containers `fecti-votes`, `-2`, `-3` in state `Created`, never started.
- Cause: Compose copies a `configs: content` file into the container
  filesystem. It refuses that for a `read_only` service.
- Fix PR: drop `read_only`, keep `user 65534`, `cap_drop ALL`,
  `no-new-privileges` and the memory limit. The tainted stacks get replaced on
  the next apply.

## Apply 2 (PR #261 `0ea3285`, then the remaining #260 steps, 21:28–21:37 UTC)

All from the clean detached checkout `.worktrees/apply-pr260` at `0ea3285`.
State backups: `terraform.tfstate.pre-apply-main-pr261-*`, `…-pr260-rproxy-*`,
`…-pr260-pihole-*`.

1. `-target=portainer_stack.fecti_votes`: the 3 tainted stacks were replaced.
   Terraform again reported `409 … deployment is already in progress` and
   tainted them. Portainer API showed status 1 and deployment status success
   for stacks 182, 183, 184, and all three containers were `Up (healthy)`.
   The 409 is the provider's finalize call racing Portainer's async deploy.
   I ran `terraform untaint` on the three (state only). The plan then showed
   "No changes".
2. `reverse_proxy{,_2,_3}`: 3 changed, +85 lines each, 0 removed. Redeployed
   `reverse-proxy-3`, `-2`, then `reverse-proxy`, one at a time. Each rproxy
   answered `fecti.d` with 200 (28 projects, valid certificate). `karma.d`
   still answered 200 on each.
3. `pihole_2`, `pihole_3`: +5 lines each. Redeployed pihole-3, checked, then
   pihole-2. `scripts/sync-host-overrides.py --apply --no-pfsense` pushed
   `04-d-lcamaral-com.conf` to pihole-1 and reloaded FTL. All three piholes
   answer `fecti.d.lcamaral.com` with .28, .48, .49.

### Live check, 21:37–21:38 UTC, from the Mac on the LAN

- `dig fecti.d.lcamaral.com` (system resolver): .28, .48, .49.
- `GET https://fecti.d.lcamaral.com/`: 200 in 0.05–0.07 s, 28 projects,
  3115 votes. `/votes.json` 200. HTTP redirects to HTTPS (301).
- The first request after a pause got data from 21:35:21 with `max-age=1` and
  started a refresh. 20 s later the data was from 21:37:40 with `max-age=7`.
- Each rproxy host has its own app copy and its own 30 s cache.

## Cloudflare part

Moved to its own PR, together with this evidence update. It waits for the
user to accept the DNS record, the tunnel ingress entry and the cache rule by
name.

## Apply 3 (PR #262 `fc106a6`, Cloudflare, 21:41–21:46 UTC)

From the clean detached checkout `.worktrees/apply-pr260` at `fc106a6`.
State backup `terraform/cloudflare/terraform.tfstate.pre-apply-main-pr262-*`.
Acceptance recorded above (21:39:54 UTC).

- Plan with the 3 targets: 2 to add, 1 to change. Same as the PR.
- `cloudflare_dns_record.fecti_cf_tunnel`: created (`bb0bdf62…`).
- `cloudflare_zero_trust_tunnel_cloudflared_config.bologna`: updated.
- `cloudflare_ruleset.cache_settings`: **failed**, `POST /zones/…/rulesets`
  returned `403 {"code":10000,"message":"Authentication error"}`. A read-only
  list of the zone rulesets showed it was not created. One retry got the same
  403. The API token has no permission to edit cache rules. The token cannot
  edit itself; only the user can add the permission in the dashboard.
- The token also gets `9109 Unauthorized` on `GET …/ssl/certificate_packs`.

### Live check, 21:46 UTC, from the Mac

- The edge certificate for `fecti.cf.lcamaral.com` (Google Trust Services WE1)
  was issued about 60 s after the DNS record. Before that, TLS failed with
  `handshake failure`.
- `GET https://fecti.cf.lcamaral.com/`: 200 in 0.12–0.16 s, 28 projects,
  3182 votes. `server: cloudflare`, `cf-cache-status: DYNAMIC`.
  `/votes.json` 200. POST 403.
- Data age stayed within the app's 30 s cache (21:45:35, then 21:45:57).
- `auth.cf`, `grafana.cf`, `login.cf` and `fecti.d` still answer.

### State after apply

- Public page: live. The 30 s cache is the app's own cache. Cloudflare passes
  every request through (`DYNAMIC`) until the cache rule exists.
- Drift: `main` defines `cloudflare_ruleset.cache_settings`, the zone does not
  have it. A plan of this root shows "1 to add" for it until the token gets
  the permission and the rule is applied.

## "Math" vote button (21:50–22:00 UTC)

User asked for a green "Math" button that calls `/votar/3440` in the
background, stays on the page, and plays "+1" only on an HTTP 2xx.

Read-only checks of FECTI (`GET /trabalho/3440`, no `/votar/` call):

- The vote is a plain GET link. The only state is the `fecti_session` cookie
  (HttpOnly, no SameSite attribute). No CAPTCHA, no form token.
- No CORS headers, and `X-Frame-Options: SAMEORIGIN`. A browser on another
  origin cannot read the status of a call to FECTI.

So the 2xx gate is not possible from the browser. A server-side relay could see
the status, but every click would become a vote from the homelab IP with no
FECTI session. That likely bypasses FECTI's one-vote limit, so it was not built.
User chose option A: open FECTI's vote link in a new tab, and play "+1" only
when the count of 3440 went up.

Tests against a fake local FECTI (no real vote cast), headless Chrome:

- Vote counted: new tab opened on `/votar/3440`, page stayed. "+1" shown,
  colour `rgb(26, 143, 58)`, weight 800, `2.1s steps(8)`, removed after the
  animation. Count cell 259 to 260.
- Vote not counted: no "+1", count unchanged.
- `/live/3440` returns the count. `/live/<other id>` returns 404.

Cache rule retry at 21:49 UTC from `ed0d970`: still `403 Authentication error`.

## Cold-start 503 (22:04 UTC) and fix

After the #264 redeploy, `fecti.d` returned 503 three times in 0.05 s from
`fecti-votes` on dockermaster (restarted 13 s earlier). The log showed
`scraped 28 projects in 13.9s` at 22:05:06, after which it answered 200.
Cause: while the first scrape ran, other requests found no data and no
refresh to start, so they got 503 at once. Fix: start the first scrape at
boot and make requests wait (up to 40 s) for it. Local test: three requests
0.5 s after start all got 200 after 13.8 s, with one scrape.
