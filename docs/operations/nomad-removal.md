# Remove Project NOMAD

NOMAD was a proof of concept. This page lists all its parts and the order to delete them.
Nothing here runs until the owner says so.

Mapped on 2027-01-01 from `origin/main` at `a92fe86` and from read-only checks of the live systems.

## Parts

| Where | Parts | Removed by |
| --- | --- | --- |
| Terraform | `portainer_stack.nomad`, `portainer_stack.nomad_embedding_eval`, `data.vault_kv_secret_v2.nomad` | apply |
| ds-2, made by NOMAD itself | `nomad_qdrant`, `nomad_kiwix_server`, `nomad_kolibri_2` | `teardown children` |
| rproxy, 3 hosts | vhosts for `nomad.d`, `kiwix.d`, `kolibri.d` | apply |
| Pi-hole 2 and 3 | 9 DNS records | apply |
| Pi-hole 1 | same records | `sync-host-overrides.py` |
| Prometheus, 2 copies | probe targets (built from the vhost list) | apply |
| ds-2 Docker | volumes `nomad_dozzle-data`, `nomad-embedding-eval_*`; 3 networks; images | `teardown hosts` |
| ds-2 disk | `/opt/project-nomad` (4.5 GB: MySQL, Redis, Ollama, OAuth files) | `teardown hosts` |
| ds-2 Docker login | `ghcr.io` | `teardown hosts` |
| NAS | `/nfs/dockermaster/nomad` (78 GB ZIM, 146 GB maps, 2 GB Qdrant) | `teardown data` |
| Vault | `secret/homelab/nomad`, `secret/homelab/ghcr` | `teardown secrets` |
| GitHub | private repo `luiscamaral/project-nomad` (6 branches) and its container package | by hand |
| Google account | access granted to CLIProxyAPI for chat | by hand: revoke it |
| This repo | compose files, tests, script, docs, submodule | the PR |
| This repo, local | 16 `*nomad*` branches, local and remote | after the PR |

Not NOMAD, keep: volumes `litellm_*` and `synology-search_qdrant-storage`, image `python:3.13-alpine`.

Not checked: NAS snapshots and backups of the data, and the Proxmox Backup Server copies of ds-2.
They keep the data until they rotate.

## Order

1. Merge the PR after CI passes.
2. `scripts/nomad-teardown.sh children --execute`
3. Apply from a clean checkout of merged `main`, only these targets:

   ```sh
   terraform apply -state=<main checkout>/terraform/portainer/terraform.tfstate \
     -target=portainer_stack.nomad -target=portainer_stack.nomad_embedding_eval \
     -target=portainer_stack.pihole_2 -target=portainer_stack.pihole_3 \
     -target=portainer_stack.prometheus -target=portainer_stack.prometheus_2 \
     -target=portainer_stack.reverse_proxy -target=portainer_stack.reverse_proxy_2 \
     -target=portainer_stack.reverse_proxy_3
   ```

4. Reload the changed stacks with `scripts/portainer-redeploy.py`, **one proxy at a time**.
   Check each proxy is healthy before the next. A blind restart took proxies down on 2026-11-15.
5. `scripts/sync-host-overrides.py --no-pfsense` (dry run), then add `--apply`.
6. `scripts/nomad-teardown.sh hosts --execute`
7. `scripts/nomad-teardown.sh check`
8. Delete data and secrets: `teardown data --execute`, then `teardown secrets --execute`.
9. Delete the GitHub repo and package in the web UI. Revoke the Google access.

Plan on 2027-01-01: 0 to add, 9 to change, 2 to destroy.
Two of the nine, `alertmanager_1` and `freeswitch`, are older drift and not part of this work.
The targets above leave them out, which leaves 7 changes and 2 destroys.

## Rollback

Before step 6, revert the PR and apply the same targets. Docker recreates the stacks from the data
that is still on disk. After step 6 the databases are gone. After step 8 nothing can be restored
from this repo.

## Optional, decide later

ds-2 was grown from 24 GB to 48 GB of memory for NOMAD. Shrinking it needs a VM restart.
