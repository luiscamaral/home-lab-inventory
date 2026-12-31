# pfSense ACME package overrides

`pfSense-pkg-acme` 1.3.2 bundles acme.sh 3.1.5. Its DreamHost DNS hook still uses the
retired `api.dreamhost.com/?key=...&cmd=...` API, which now returns an HTML landing page.
Renewals fail with a Let's Encrypt NXDOMAIN error.

`dnsapi/dns_dreamhost.sh` is the upstream acme.sh 3.1.8 version of the DreamHost hook.
It uses the DreamHost API v1 (`https://api.dreamhost.com/v1`) with a Bearer key.

- Source: <https://github.com/acmesh-official/acme.sh/blob/3.1.8/dnsapi/dns_dreamhost.sh>
- SHA-256: `b262effc957a66aba4b95c24067938d45899b2c81f3f882b490ee75f4f8fdc08`
- Installed on pfSense at: `/usr/local/pkg/acme/dnsapi/dns_dreamhost.sh`
- First install keeps the package original at `dns_dreamhost.sh.pfsense-pkg-orig`.

Sync with `scripts/sync-pfsense-acme-dreamhost-dnsapi.py`:

```text
scripts/sync-pfsense-acme-dreamhost-dnsapi.py           # dry run
scripts/sync-pfsense-acme-dreamhost-dnsapi.py --check   # exit 1 on drift
scripts/sync-pfsense-acme-dreamhost-dnsapi.py --apply
scripts/sync-pfsense-acme-dreamhost-dnsapi.py --rollback
```

A `pfSense-pkg-acme` update overwrites the file. Re-run `--apply` (or `--check`) after any
package update. Remove this override once the package bundles acme.sh 3.1.8 or newer.
