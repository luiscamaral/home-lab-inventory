# NAS NFS Exports

`nas/nfs/exports.yml` is the declarative source of truth for `/etc/exports` on the Synology NAS (`nas`).

## Why This Is File-Managed

The NAS uses subdirectory NFS exports such as `/volume2/video/cameras` and `/volume2/shared/servers`.
The Synology DSM web interface cannot configure subdirectory exports and overwrites `/etc/exports` when saved.
Manage all NFS export changes in `nas/nfs/exports.yml` and apply them with `scripts/sync-nas-exports.py`.

## Usage

```bash
# Dry-run diff against live /etc/exports
scripts/sync-nas-exports.py

# Exit 1 if live /etc/exports differs from exports.yml
scripts/sync-nas-exports.py --check

# Back up /etc/exports, write the rendered file, run exportfs -ra, and verify
scripts/sync-nas-exports.py --apply

# Restore the latest /etc/exports.iac-backup.* file and run exportfs -ra
scripts/sync-nas-exports.py --rollback
```

## Notes

- `/etc/exports` is owned by `root:root` with mode `0600`.
- `scripts/sync-nas-exports.py` reads the NAS sudo password from macOS Keychain (`nas-sudo-password`) or Vault
  (`secret/homelab/nas-sudo-password`) and pipes it to `sudo -S` on stdin.
- If `exportfs -ra` fails during `--apply`, the script restores the backup and reloads exports automatically.
- `/volume2/video` grants read-only access to `192.168.48.44/30` (`dockermaster`, `dockerserver-1`, `dockerserver-2`),
  squashed to `uid=187774` (`sc-jellyfin`) and `gid=65538` (`shared`).
