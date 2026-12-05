# REST API reinstall and accepted GUI changes: approval

Recorded UTC: 2026-12-05T03:33:10Z

User's exact words, 2026-12-05:

> Caveat: make sure the restore would only touch restoration of API configuration, and will not touch any other
> pfsense configuration or reset current working configuration to any other untested or previous state.
>
> Complete the full plan next, considering the caveat.

The plan it approves:

- Install the REST API for 26.07.2 and restore its backup.
- Accept the live firewall limits, PHP memory and `nmbclusters`.
- Keep the `opt6` block rule and the PS5 rule. Accept the live cron and DHCP descriptions.
- Apply NordVPN (PR #230) once the token is stored.

## How the caveat is met (checked before the apply)

- `backup.json` holds only the REST API package settings: 22 keys, one API key, two access-list entries.
- The package restore code (`RESTAPISettings::restore_from_backup`, v2.11.1) writes only
  `installedpackages/package/<RESTAPI id>/conf`, then calls `write_config`. Nothing else.
- `backup.json` equals the settings that were live before the removal. The source is `config-1795756785.xml`
  (2026-11-26 22:19:45 MST). It has the same key hash and the same access list. The only difference is empty CDATA encoding.
- The Keychain `pfsense-api-token` hashes (sha512) to the key in `backup.json`.
- The install also registers the package, adds its menu entry and its own cron jobs, and restarts the GUI.
- `scripts/sync-pfsense-restapi.py` snapshots `config.xml` first. Afterwards it fails if any other path changed.
- No pfSense config revision is restored. Firewall rules, NAT, UPnP and the rest stay as they are.
- Asset: `pfSense-26.07.2-pkg-RESTAPI.pkg` from pfrest release v2.11.1, SHA-256 from the GitHub release
  (`cea1617f…3040`), checked on pfSense before `pkg-static add`.
