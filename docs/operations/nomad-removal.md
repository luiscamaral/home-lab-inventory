# Project NOMAD removal

NOMAD was a proof of concept. The owner ordered its removal on 2027-01-01 ("delete NOMAD now").
It was removed the same day. PR #294 holds the code change and the full parts list.

## Removed

| Where | What |
| --- | --- |
| Portainer | stacks `nomad` and `nomad-embedding-eval` |
| `dockerserver-2` | all `nomad_` containers, 4 volumes, 3 networks, images, `/opt/project-nomad`, `ghcr.io` login |
| Web proxies, Pi-hole, Prometheus | `nomad.d`, `kiwix.d`, `kolibri.d` vhosts, DNS records and probes |
| NAS | `/nfs/dockermaster/nomad`, 226 GB |
| Vault | `secret/homelab/nomad`, `secret/homelab/ghcr` |
| This repo | compose files, tests, script, docs, submodule, 17 branches |

File and branch lists: `docs/operations/evidence/2027-01-01-nomad-removal/`.

## Checks after removal

- Targeted Terraform plan: no changes.
- All three web proxies answer the same status codes as before for 11 host names.
- Prometheus has no NOMAD probe targets.

## Left for the owner

- Delete the GitHub repo `luiscamaral/project-nomad` and its container package.
- Revoke the Google account access that the chat proxy used.

## Not checked

NAS snapshots, NAS backups and Proxmox Backup Server copies may still hold the data until they rotate.

## Optional

`dockerserver-2` still has the 48 GB of memory it was given for NOMAD. Shrinking it needs a restart.
