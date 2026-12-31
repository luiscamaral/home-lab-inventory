# pfSense ACME renewal failure, 2026-12-31 05:27–05:45 MST

Scope: pfSense ACME package, cron, logs `/tmp/acme/*/acme_issuecert.log`, `/var/log/system.log`,
live cert expiry. Read-only checks. No changes made. Redacted: API keys and tokens.

## Direct observations

### Failures in `/var/log/system.log` (Dec 31)

- 03:16 `renewing certificate: home.lcamaral.com` -> 03:21 `Failed to renew certificate for home.lcamaral.com`
- 03:21 `pfsense` -> 03:41 `Failed to renew certificate for pfsense`
- 03:41 `d.lcamaral.com` -> 03:46 `Failed to renew certificate for d.lcamaral.com`
- 03:46:46 cron `ACME` (`acme_command.sh renewall`): cf.lcamaral.com skipped ("Renewal number of days not yet reached")
- 04:13:29 and 05:25:01 manual/GUI renewal of `home.lcamaral.com`; latest attempt failed at 05:30:06.
- Daily cron: `/etc/crontab` 03:16 `acme_command.sh renewall`.

### Why it fails

- Let's Encrypt error (home, d): `DNS problem: NXDOMAIN looking up TXT for _acme-challenge.<domain>`.
- The TXT record is never created. acme.sh log shows the DreamHost add call returns `200 text/html` — the
  DreamHost API landing page ("The DreamHost API!"), not JSON. The old dns_dreamhost.sh only fails when the
  response has `"Message":"..."`, so it logs "The TXT record has been successfully added." falsely.
- pfsense cert log: `Error checking DNS.` (same cause).
- Direct test from pfSense with a read-only call to `https://api.dreamhost.com/?key=<key>&cmd=api-list_accessible_cmds&format=json`
  and `dns-list_records` -> `http=200 content-type=text/html` 6167-byte landing page. Also from the Mac with a
  bogus key the same landing page.
- `dig +short NS lcamaral.com` -> `ns1/ns2/ns3.dreamhost.com` (DreamHost is still authoritative). No TXT present
  at `_acme-challenge.home.lcamaral.com`. SOA serial 2026122103 (zone last changed 2026-12-21).

### ACME client / package versions (live)

- `pkg info`: `pfSense-pkg-acme-1.3.2` (latest in the pfSense repo; `pkg upgrade -n` shows no update).
- Bundled `/usr/local/pkg/acme/acme.sh --version`: `v3.1.5` (files dated Aug 7 2026).
- `/usr/local/pkg/acme/dnsapi/dns_dreamhost.sh`: legacy API only (`api.dreamhost.com/?key=...&cmd=dns-add_record...`).

### Certificates (live, `/conf/acme/*.crt`)

| Cert | Issued (notBefore) | Expires (notAfter) | renewafter | First failing log |
|---|---|---|---|---|
| home.lcamaral.com | 2026-10-11 | 2027-01-09 08:22 UTC | 26 d | Dec 13 03:21 (21 failures) |
| pfsense (*.home) | 2026-11-17 | 2027-02-15 09:17 UTC | 48 d | Dec 28 03:41 (`Error checking DNS`) |
| d.lcamaral.com | 2026-11-26 | 2027-02-24 09:17 UTC | 60 d | Dec 25 03:26 (7 failures) |
| cf.lcamaral.com | 2026-12-10 | 2027-03-10 09:17 UTC | 60 d | not due until ~Jan 9; will fail the same way |

home.lcamaral.com expires in 9 days (2027-01-09).

### Config / token (live)

- Each `dns_dreamhost` domain entry on all 4 certs (14 domains total) has `dns_dreamhostdh_api_key` set to a
  16-character legacy key (value redacted).
- Vault `secret/homelab/dreamhost` field `api_token` (read via pfSense, value not printed): 16 chars, legacy format.
- Repo `scripts/sync-pfsense-acme-certificates.py` reads that Vault field and sends it only when a domain is created.

## External evidence (web, 2026-12-31)

- DreamHost retired the legacy `api.dreamhost.com/?key=&cmd=` API in late November 2026. It now returns the
  HTML landing page. New API: `https://api.dreamhost.com/v1` with `Authorization: Bearer <key>`; old keys do
  not work. Key needs `dns:read` (list) and `dns:write` (add/remove).
- acme.sh issue #7447 and PR #7459 "Update DreamHost DNS API to v1" (merged 2026-12-07) fix `dns_dreamhost.sh`.
  Checking tags: 3.1.5, 3.1.6, 3.1.7 do NOT contain `/v1/dns` in the script; 3.1.8 does (latest release 3.1.8,
  2026-12-10; master is 3.1.9).
- Source: https://github.com/acmesh-official/acme.sh/pull/7459, https://github.com/acmesh-official/acme.sh/issues/7447

## Conclusion

Cause: the ACME package on pfSense bundles acme.sh 3.1.5 with the old DreamHost DNS script. DreamHost retired
that API. TXT records are never created, so Let's Encrypt fails validation with NXDOMAIN. The old script also
hides the failure because it treats the HTML page as success.

## Proposed fix (not applied)

1. Create a new DreamHost API key with DNS read + write scope (DreamHost panel). Old legacy keys do not work
   with `/v1`. Store it in Vault `secret/homelab/dreamhost` field `api_token`.
2. Update `dns_dreamhostdh_api_key` for all 14 dns_dreamhost domains on pfSense to the new key (GUI per cert or
   extend the repo sync). Keep it out of logs.
3. Replace the legacy DNS hook so ACME uses `/v1`: either upgrade `pfSense-pkg-acme` when Netgate ships a
   package with acme.sh >= 3.1.8 (currently 1.3.2 / 3.1.5), or deploy upstream acme.sh 3.1.8 `dns_dreamhost.sh`
   to `/usr/local/pkg/acme/dnsapi/` through a repo-managed sync (the package upgrade would need to re-apply it).
   A package upgrade resets the file, so a sync script must be re-run or check drift.
4. Renew `home.lcamaral.com` first (expires 2027-01-09), then pfsense, d.lcamaral.com, and cf.lcamaral.com when
   due. Verify TXT record visible via `dig` and Let's Encrypt validation passes.
5. Optional: the launch fix is subject to repo rule #1 (PR -> merge -> apply from main).

## Not checked / limits

- Did not create or test a v1 key (no new resource/key created).
- Did not check why DreamHost API returned landing page vs old 503 described in reports; observed page directly.
- Unrelated observation: pfSense DynDNS logs at 01:01 show DreamHost `unsupported_api_version` for
  homelab/wans/hbbs names; that is a separate DDNS feature, not ACME.

## Where is the DreamHost key stored? (live check, ~05:50 MST)

- macOS login Keychain (`security dump-keychain`, services + labels scanned, no secrets printed): no DreamHost item.
- macOS System Keychain: no DreamHost item.
- Vault listing `secret/`, `secret/homelab/`, `secret/data/homelab/`, `secret/terraform/`, `secret/kubernetes/`:
  only `secret/homelab/dreamhost` (and `secret/data/homelab/dreamhost`). No other DreamHost/DNS entry.
- `secret/homelab/dreamhost`: current version 1 (created 2025-09-06), one field `api_token`, 16-char legacy value
  (matches the 16-char pfSense config values; value not printed).
- Live test of the v1 API with this stored key from pfSense:
  `GET https://api.dreamhost.com/v1/dns/lcamaral.com` with `Authorization: Bearer <stored key>`
  -> `http=401 application/json {"code":"unauthorized","message":"Authentication is required."}`.
- Conclusion: the only key we hold is the legacy key, and it is rejected by the v1 API. A new v1 key with
  `dns:read` + `dns:write` scope must be created in the DreamHost panel.

## Vault secret re-check (2026-12-31 13:59 UTC / 06:59 MST)

- `secret/homelab/dreamhost` metadata: versions 1, 2; version 2 updated 2026-12-31T13:58:15Z.
- Current fields: **`api_key`** only (field `api_token` from version 1 is gone).
- `api_key`: length 70, not the old 16-char uppercase legacy format (value not printed).
- Live read-only test from pfSense: `GET https://api.dreamhost.com/v1/dns/lcamaral.com` with
  `Authorization: Bearer <api_key>` -> `http=200 application/json`, returned DNS records.
- Write scope (dns:write) not tested. The old 16-char key is still on pfSense domain entries and acme.sh 3.1.5
  still uses the legacy DNS script; neither has changed yet.
- Repo `scripts/sync-pfsense-acme-certificates.py` expects field `api_token` (VAULT_DREAMHOST_FIELD), so it
  needs to read `api_key` (or Vault needs the field renamed).

## Fix implementation (2026-12-31 ~07:00–07:20 MST)

- User created a new DreamHost API v1 key and stored it in Vault. Final field name: `api_token`
  (secret version 3, updated 2026-12-31T14:01:16Z). Value length 70.
- Live test from the Mac and pfSense: `GET https://api.dreamhost.com/v1/dns/lcamaral.com`
  with `Authorization: Bearer <api_token>` -> `200 application/json`.
- PR `fix/acme-dreamhost-v1`:
  - `pfsense/acme/dnsapi/dns_dreamhost.sh`: upstream acme.sh 3.1.8 hook (API v1, Bearer key),
    sha256 b262effc957a66aba4b95c24067938d45899b2c81f3f882b490ee75f4f8fdc08.
  - `scripts/sync-pfsense-acme-dreamhost-dnsapi.py`: installs/verifies/rolls back that hook.
  - `scripts/sync-pfsense-acme-certificates.py --push-dreamhost-token [--cert X] [--apply]`:
    PATCHes `dh_api_key` on existing `dns_dreamhost` domains from Vault and verifies the stored
    hash by reading config.xml over SSH (no secret printed).
- Dry run: 11 `dns_dreamhost` domains across the 4 certs (home 2, pfsense 1, d 1, cf 7).
- Unrelated drift noticed: `fecti.cf.lcamaral.com` and `pbs.cf.lcamaral.com` vhosts exist in
  nginx-rproxy but are not in the cf cert definition (not touched here).
