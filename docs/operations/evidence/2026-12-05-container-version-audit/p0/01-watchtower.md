# Brief: P0-1 Watchtower (agent name `p0-watchtower`)

## Situation
- Stack `terraform/portainer/stacks/watchtower.yml` runs `containrrr/watchtower:latest` (v1.7.1, built 2023-11-11, abandoned) on dm and ds-1,
  with `DOCKER_API_VERSION=1.40`, on Docker 29.x. The audit found no update sessions in its logs. Cause found by a sibling session:
  `WATCHTOWER_HTTP_API_UPDATE` disabled the schedule. PR #223 added `WATCHTOWER_HTTP_API_PERIODIC_POLLS=true` and staggered hosts. It is merged
  and applied. Logs show `Session done` at 2026-12-04 18:27 (dm: Scanned=4 Updated=1) and 18:31 (ds-1: Scanned=7 Updated=3).
- Open P0 residue: the image itself is unmaintained and runs through an old API pin. `:latest` is also unpinned.

## Goal
1. Verify live, with fresh evidence: schedule env, last sessions, what each run updated, any errors, containers excluded (`enable=false`) and included.
   Include a table: container, label, image, created date, newer tag exists?
2. Evaluate replacing it with a maintained fork (candidate: `nickfedor/watchtower`, check the repo, last release, license, flags compatibility,
   Docker 29 API support, HTTP API/metrics compatibility with the Prometheus scrape of `:8080` and the `WATCHTOWER_HTTP_API_TOKEN`).
   Check Docker Hub/GitHub yourself. Decide with evidence. If no maintained fork is clearly compatible, say so and keep the current image with a pinned digest.
3. Pin the image (exact tag or digest, no `:latest`). Remove `DOCKER_API_VERSION` pin if the new image negotiates the API.
4. Add monitoring for the failure that went unseen for 2 months: Prometheus alert when Watchtower scanned nothing / no session in 36 h
   (look at the existing rules under `terraform/portainer/stacks/` and `monitoring/`; follow how other alerts are declared). Metrics come from
   `WATCHTOWER_HTTP_API_METRICS`. Verify the metric names on the live endpoint before writing the rule.
5. Roll out one host at a time (ds-1 first, then dm) through the normal apply path. Verify a real scan session after each (use the HTTP API
   trigger or wait for the schedule; you must see `Session done` from the new image). Make sure no container gets recreated unexpectedly:
   list candidates before the first run, and use the `enable=false` label for anything that must not auto-update.
6. Do not update other services yourself. Note which `:latest` containers Watchtower will now roll (cloudflared, calibre-web, rustdesk, minio, twingate,
   postfix, portal) and warn the coordinator if any is risky.

## Done when
PR merged, applied to both hosts, new image pinned, alert rule live and shown firing-capable (rule loaded), evidence saved, `DONE:` sent.
Priority within the coordinator's plan: lowest of the three P0 items. Keep changes small.
