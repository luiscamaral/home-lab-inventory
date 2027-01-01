# pfSense booted the wrong boot environment (2027-01-01)

Collected 2027-01-01 ~13:05–13:16 MST over `ssh pfsense` (read-only commands).

## Observed before the fix
- Running BE: `quick-20260411175824_20260912225436`, pfSense 26.03.1, `/cf/conf/config.xml` dated 2026-09-12.
- `/conf/acme/*.crt` in that BE expired (Nov 7, Nov 25, Nov 29 2026) -> certificate errors.
- Shutdowns 12:10 and 12:13, boot 12:57, another boot ~13:08 (not by the agent).

## BE comparison (`bectl mount <BE> /tmp/...`, read-only)
| BE | Version | config.xml last write | Last revision |
|---|---|---|---|
| quick-20260411175824 | 26.07.2 | 2026-11-26 19:50 | Removed RESTAPI package |
| quick-20260411175824_20261126194844 | 26.07.2 | 2026-12-31 08:04 | ACME: Storing signed certificate: pfsense |
| quick-20260411175824_20261126194844_20261126221802 | 26.07 | 2026-11-26 22:18 | Restore point before upgrade |

## Agent mistake (recorded for the rules)
~13:06 the agent ran `zfs mount -o ro -O pfSense/ROOT/<BE>` to inspect BEs. Those datasets
have mountpoint `/`, so `-O` overlaid old roots on the live `/`. SSH and the web GUI stopped
working. Routing kept working. The ~13:08 reboot cleared it. Correct tool: `bectl mount <BE> <tmpdir>`.

## Action
User asked to reboot into the latest (December) BE. Agent ran
`bectl activate -t quick-20260411175824_20261126194844` and `shutdown -r now`.

## After the fix (13:16–13:30 MST)
- Booted `quick-20260411175824_20261126194844`: 26.07.2, config.xml 2026-12-31 08:04.
  Certs valid to Mar 2027 (cf Mar 10, d/home/pfsense Mar 31), served by pfsense.home and vault.d.
- User approved it as the right BE. `bectl activate` made it permanent (no `-t`).
- New BE `good-20270101-dec31-config` created with `bectl create -r` (recursive copy of the good BE).
- config.xml copied to `~/shared/80.Backups/pfsense/config-pfsense-20270101-dec31-BE.xml` (mode 600,
  holds secrets, not in git). sha256 prefix 1a70e512a267812f matches the live file.
- system.log: no "Configuration Change" after Dec 31 08:04, so nothing was lost from the good BE.

## Drift scan: all 16 sync scripts, dry run, origin/main a92fe86
In sync: acme-certificates (4/4), dreamhost-dnsapi, cron-jobs, dhcp-options, firewall-limits,
outbound-nat, printers, restapi (2.11_1), scripts, security, syslog, system-tunables.

Differences, all older than this incident (not in the Dec 31 config either):
- nordvpn: the whole tunnel is missing. Same plan as 2026-12-05; Keychain `nordvpn-access-token` is
  still missing, so PR #230 was merged but never applied.
- host-overrides: `postfix-relay.d.lcamaral.com -> 192.168.59.14` (PR #113) not on pfSense.
- acme-actions: home.lcamaral.com action status `enable` -> `active` (field value only).
- dhcp-static-mappings: printer descr escaping, pfSense reports noop.
- acme-certificates warning: vhosts `fecti.cf` and `pbs.cf` are not in the cf cert YAML.
