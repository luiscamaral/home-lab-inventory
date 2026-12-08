# DreamHost legacy API retired: pfSense DynDNS and ACME, 2026-12-08

- Collected: 2026-12-08 01:01 to 01:15 MST, read-only, by an agent over `ssh pfsense`, `dig`, and web search.
- Trigger: NAS Log Center alert at 01:01:12 for `ERROR [phpDynDNS] (hbbs.home.lcamaral.com): PAYLOAD:
  {"code":"unsupported_api_version","message":"The requested api version is not supported",...}`.
- Not checked: the DreamHost panel, the API key in Vault, the new v1 API with any key. No API call was made.
- No changes were made.

## Direct observations

### DynDNS (pfSense Services > Dynamic DNS)

1. Five entries, all `type=dreamhost`: `homelab.lcamaral.com`, `wan1.home`, `wan2.home` (interface `opt1`),
   `hbbr.home`, `hbbs.home`.
2. `system.log` has 103 `ERROR [phpDynDNS]` lines. The oldest is "Nov 24 01:01" (the line has no year). Since
   2026-12-06, every run at 01:01 logs `unsupported_api_version` for all five names.
3. `/etc/inc/dyndns.class` posts to `https://api.dreamhost.com/` with `cmd=dns-add_record`, `dns-remove_record`
   and `dns-list_records`. That is the legacy API.
4. The last cache entries with a real address are from 2026-11-11 (`136.38.130.122`). The five newer cache files
   hold `0.0.0.0`.
5. Public answers (`@1.1.1.1` and `@ns1.dreamhost.com`) at 01:05:
   - `homelab.lcamaral.com`: no A record
   - `wan1.home.lcamaral.com`: `136.38.130.122` (matches WAN1 `igc0`)
   - `wan2.home.lcamaral.com`: `136.38.130.122`. WAN2 (`opt1`) has `192.168.12.32`, a private address behind
     another router. The record shows WAN1, not WAN2.
   - `hbbr.home.lcamaral.com`: `192.168.59.11`, `hbbs.home.lcamaral.com`: `192.168.59.10` (private addresses)

### ACME (pfSense-pkg-acme 1.3.2)

6. All four certificates use `dns_dreamhost` (also in `pfsense/acme-certificates.yml`).
7. `/usr/local/pkg/acme/dnsapi/dns_dreamhost.sh` has `DH_API_ENDPOINT="https://api.dreamhost.com/"` (legacy).
8. Certificates:

   | Name | Issued | Expires | Next renewal (lastrenewal + renewafter) |
   | --- | --- | --- | --- |
   | home.lcamaral.com | 2026-10-11 | 2027-01-09 | 2026-11-06 |
   | pfsense | 2026-11-17 | 2027-02-15 | 2027-01-04 |
   | cf.lcamaral.com | 2026-11-11 | 2027-02-09 | 2027-01-10 |
   | d.lcamaral.com | 2026-11-26 | 2027-02-24 | 2027-01-25 |

9. The last successful renewal was `d.lcamaral.com` on 2026-11-26 03:16.
10. On 2026-11-23 the renewal check logged "Renewal number of days not yet reached" for `home.lcamaral.com`,
    although `lastrenewal + renewafter` was 2026-11-06. The cause is unknown.

## External sources (web, 2026-12-08)

- acme.sh issue #7447 (2026-11-26): DreamHost retired its legacy API. The maintainer says legacy keys do not
  work with the new API. A new key with DNS read and write access is needed.
- acme.sh commit ef65d66 (2026-12-07, `dev` branch): `dns_dreamhost.sh` moved to `/v1/dns/{domain}` with
  `Authorization: Bearer`.
- opnsense/plugins issue #6014: "DreamHost retired their API on December 1".
- qdm12/ddns-updater issue #1254 (2026-11-26): the DreamHost provider is broken.
- No pfSense fix was found for `dyndns.class` or `pfSense-pkg-acme`.

## Hypotheses

- Every ACME renewal through `dns_dreamhost` will fail until both the script and the key change.
- DynDNS does not keep the `hbbr`, `hbbs` and `wan2` records now. Someone possibly set them by hand after 2026-11-11.

## Unknowns

- Whether the current key works with the v1 API. The sources say it does not.
- Why `home.lcamaral.com` was not renewed after 2026-11-06.
