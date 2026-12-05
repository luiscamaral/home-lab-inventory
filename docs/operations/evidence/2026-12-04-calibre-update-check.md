# Calibre update check, 2026-12-04

- Collected: 2026-12-05T00:44Z to 00:55Z (2026-12-04 evening MST)
- Collected by: pi agent, read-only. No changes were made.
- Host: dockerserver-1 (ds-1), containers `calibre` and `calibre-web`
- Repo source checked: `origin/main:terraform/portainer/stacks/calibre.yml`, `terraform/portainer/stacks/watchtower.yml`

## Sources and commands

| What | Command or source |
|---|---|
| Running images | `ssh dockerserver-1 docker ps --filter name=calibre` |
| Calibre version | `docker exec -u abc -e HOME=/config calibre /opt/calibre/calibre --version` |
| Installed plugins | `calibre-customize -l` and `calibre-debug` script with `initialized_plugins()` |
| Latest plugin versions | `https://code.calibre-ebook.com/plugins/plugins.json.bz2`, fetched inside the container with calibre's own HTTPS helper. The Mac curl failed TLS for that host. |
| Blocked plugins | `calibre.customize.ui.BLACKLISTED_PLUGINS` |
| Latest images | Docker Hub tags API for `linuxserver/calibre` and `linuxserver/calibre-web` |
| Upstream releases | GitHub API, latest release of the calibre, calibre-web and noDRM DeDRM_tools repos |
| Watchtower | `docker inspect watchtower` env (secrets filtered out), `docker logs --tail 15 watchtower` |

## Direct observations

### Calibre desktop

- Running `linuxserver/calibre:v9.17.0-ls430` (calibre 9.17), up 5 days, healthy. Matches repo pin.
- Newest tags on Docker Hub: `v9.20.0-ls437` (2026-12-04), `v9.19.0-ls436`, `v9.18.0-ls433`.
- GitHub latest calibre release: v9.20.0 (2026-12-04).

### Plugins with updates in the calibre index

| Plugin | Installed | Latest |
|---|---|---|
| FanFicFare | 4.62.0 | 4.63.0 |
| KFX Input | 2.34.2 | 2.35.0 |
| Modify ePub | 1.8.11 | 1.8.14 |
| Quality Check | 1.15.0 | 1.15.1 |
| Smashwords (store) | 1.0.1 | 1.0.2 |

Up to date: Annotations 1.17.13, Count Pages 1.15.3, Extract ISBN 1.6.7, Find Duplicates 1.10.11,
KOReader Sync 0.8.2, KindleUnpack 0.84.0, PDF Cover 0.1.0.

### Plugins not in the calibre index

- DeDRM 7.2.1 and Obok DeDRM 7.2.1. Latest noDRM GitHub release is v10.0.3 (2022-07-13).
- Read Audiobooks metadata 0.1.1: not in the index. Not checked.

### Registered but blocked plugins

`KePub Input`, `KePub Output`, `KePub Metadata Reader`, `KePub Metadata Writer` and `KoboTouchExtended`
are registered in `customize.py.json` and their zips are in `/config/.config/calibre/plugins`.
Each loads without error when loaded by hand, but calibre does not start them.
All five are in calibre's `BLACKLISTED_PLUGINS`.
Leftover config files without a zip: `Goodreads Sync.json`.

### calibre-web

- Running `lscr.io/linuxserver/calibre-web:latest`, label `0.6.26-ls378`, build date 2026-04-12.
- Newest Docker Hub tag: `0.6.27-ls412` (2026-11-29). GitHub latest: 0.6.27 (2026-08-08).
- Watchtower label is `true`.

### Watchtower on ds-1

- Env includes `WATCHTOWER_SCHEDULE=0 0 4 * * *`, `WATCHTOWER_HTTP_API_UPDATE=true`, `WATCHTOWER_LABEL_ENABLE=true`.
  No `WATCHTOWER_HTTP_API_PERIODIC_POLLS`.
- Every start log since 2026-10-04 says `Periodic runs are not enabled.`

## Hypotheses (not verified)

- Watchtower ignores its schedule because the HTTP update API is on without periodic polls.
  That can explain why calibre-web is still on ls378. Other label-enabled containers on ds-1
  are probably stale too. Not checked.
- The KePub and KoboTouchExtended plugins were blocked because calibre now has KEPUB support built in.
  Source code comments were not read.

## Not checked

- Calibre plugins on any other host. The desktop UI was not opened.
- Release notes for calibre 9.18 to 9.20 and for calibre-web 0.6.27.
- Whether DeDRM 10.x keeps the keys in `dedrm.json`.

## Follow-up: calibre bumped to v9.20.0-ls437 (PR #222)

- Merged as 1b23bdd. Applied from a clean `main` checkout at about 2026-12-05T00:56Z with `-target=portainer_stack.calibre`.
- Checked live at 2026-12-05T00:57Z: image `v9.20.0-ls437`, `calibre 9.20`, healthy.
  HTTPS gives 401 without auth and 200 with auth on both URLs. 14 of 14 user plugins load.
- calibre-web was not recreated. It still runs `0.6.26-ls378`.
- The plugin and Watchtower findings above are still open.

## Follow-up: plugins updated (2026-12-05 about 01:10Z)

- Backup: `/config/plugins-backup-20261204-181216.tgz` in the calibre container. It holds the plugins folder and `customize.py.json`.
- The four update zips came from the calibre plugin index. They were installed with `calibre-customize -a`.
- Removed with `calibre-customize -r`: the four KePub plugins and KoboTouchExtended.
- DeDRM and Obok: noDRM v10.0.3 release zip (SHA-256 `8649e30e…a62849`), installed with `calibre-customize -a`.
  Before that, `dedrm.json` and `obok_dedrm_prefs.json` were copied to `*.pre-v10-<time>`.
  The `dedrm.json` hash did not change. It holds 1 serial and no other keys.
- Container restarted. At 2026-12-05T01:14Z, `calibre-customize -l` lists FanFicFare 4.63.0, KFX Input 2.35.0,
  Modify ePub 1.8.14, Quality Check 1.15.1, DeDRM 10.0.3 and Obok DeDRM 10.0.3. No KePub or KoboTouchExtended plugins remain.
- User preference (2026-12-05): use calibre's own tools for plugin work, not scripts run with `calibre-debug`.

## Follow-up: Watchtower fixed (PR #223)

- Merged as 6ea5e24 and applied at 2026-12-05 01:25Z. Both hosts now log a scheduled first run.
  dockermaster runs at 04:00 and ds-1 at 04:30.
- Supervised run through the HTTP API: dockermaster updated 1 and failed 0. ds-1 updated 3 and failed 0.
- calibre-web now runs `0.6.27-ls412`. `/login` returned 200 at 01:33Z.
- Not updated: minio, because `minio/minio` pulls are denied. The homelab portal containers also stayed, because Watchtower has no zot login.
