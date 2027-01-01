# Memory: FECTI vote board

Saved from the AI sessions that built and ran it (pi agents `inv-fecti-votes-page`,
`inv-fecti-cf-section` and others, 2026-12-12 to 2026-12-19) and from the retirement session.

## What the user asked for

- 2026-12-12: a page with every project name and vote count from FECTI category 15, auto refresh,
  htmx first. Then: build it in this repo, serve it on a `cf` name, render on the server, cache 30 s.
- Also reachable from the LAN (`fecti.d.lcamaral.com`). Deploy as soon as possible.
- The user accepted the three Cloudflare resources by name: the DNS record `fecti.cf.lcamaral.com`,
  the `bologna` tunnel route and the cache rule `fecti_votes_30s` (all free plan).
- A green "Math" glyph to vote for project 3440 and show an animated "+1".
- 2027-01-01: retire it and archive everything, with AI instructions and memory.

## Decisions

- Vote button, option A: open FECTI's own vote link in a new tab and play the "+1" animation.
  A background call from our page would have had to carry FECTI's session cookie for the visitor,
  and that likely bypasses FECTI's one-vote limit. It was not built.
- The page renders on the server. The browser only polls `/live/3440` for the one counter.
- One app copy per rproxy host, on the `rproxy` bridge network with alias `fecti-votes`.
  No `docker-servers-net` address.
- `app.py` goes in as a Compose `configs:` entry on the stock `python:3.13-alpine` image. Nothing to build.

## Lessons

- Compose cannot write a `configs: content` file into a `read_only` container. The first apply failed
  with "file is the sole supported option". Fix: drop `read_only` (#261).
- The Portainer provider does not restart containers when only `configs:` content changes.
  After an apply, redeploy each copy with `scripts/portainer-redeploy.py`, one at a time.
- A cold container returned 503 until the first scrape finished. Fix: warm the cache at boot and
  make the first request wait (#265).
- FECTI's category page took 21-27 s. A 20 s timeout failed every refresh, so data went 52-81 h stale.
  Fix (#272): read the project list every 15 min with a 90 s limit, refresh only the 28 project pages,
  back off 30/60/120 s after failures, and let `/live` calls share one request.
  Root cause: `evidence/2026-12-16-fecti-votes-scrape-timeout.md`.
- The cache rule `fecti_votes_30s` was never created. The Cloudflare token gets 403 on zone rulesets and the
  user did not add that right. The code stayed in `main` as a pending create until this retirement (#263).
- Regex parsing fails quietly. If FECTI changes its HTML, counts become 0, not an error.
- Test against a fake local FECTI for failure paths, so no real vote is ever cast.
