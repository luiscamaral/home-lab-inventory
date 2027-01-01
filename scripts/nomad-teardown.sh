#!/usr/bin/env bash
# Remove the Project NOMAD leftovers that Terraform does not own.
# Order and rollback limits: docs/operations/nomad-removal.md
#
#   scripts/nomad-teardown.sh STAGE            # dry run, prints what would run
#   scripts/nomad-teardown.sh STAGE --execute  # run it
#
# Stages: children (before terraform apply), hosts (after apply),
#         data (irreversible, ~224 GB on the NAS), secrets (irreversible), check
set -euo pipefail

HOST=dockerserver-2
STAGE="${1:-}"
EXEC=0
[[ "${2:-}" == "--execute" ]] && EXEC=1

# Runs one fixed command on ds-2 as root.
remote() {
  if ((EXEC)); then
    echo "+ $1"
    # shellcheck disable=SC2029
    ssh -o BatchMode=yes "$HOST" "SUDO_ASKPASS=\$HOME/.config/bin/answer sudo -A sh -c $(printf '%q' "$1")"
  else
    echo "[dry-run] ds-2: $1"
  fi
}

case "$STAGE" in
children)
  # nomad_admin creates qdrant, kiwix and kolibri. Stop it first so it cannot recreate them.
  remote "docker stop -t 60 nomad_admin"
  remote "docker rm -f nomad_qdrant nomad_kiwix_server nomad_kolibri_2"
  ;;
hosts)
  if ssh -o BatchMode=yes "$HOST" 'docker ps -a --format "{{.Names}}"' | grep -q '^nomad_'; then
    echo "nomad_ containers still exist. Run 'children' and the terraform apply first." >&2
    ((EXEC)) && exit 1
  fi
  remote "docker volume rm nomad_dozzle-data nomad-embedding-eval_models nomad-embedding-eval_reranker-models nomad-embedding-eval_results || true"
  remote "docker network rm project-nomad_default nomad_logs nomad-embedding-eval_default 2>/dev/null || true"
  # python:3.13-alpine stays: fecti-votes uses it. No -f, so an image in use is kept.
  for image in \
    ghcr.io/luiscamaral/project-nomad:v1.35.1-custom-macvlan \
    ghcr.io/luiscamaral/project-nomad:v1.35.1-custom-private-ports-2 \
    ghcr.io/luiscamaral/project-nomad:v1.35.1-custom-qdrant-timeout \
    ghcr.io/luiscamaral/project-nomad:v1.35.1-custom \
    ghcr.io/crosstalk-solutions/project-nomad:v1.35.1 \
    ghcr.io/crosstalk-solutions/project-nomad-disk-collector:v1.31.1 \
    ghcr.io/kiwix/kiwix-serve:3.8.2 ghcr.io/kiwix/kiwix-serve:3.8.1 \
    learningequality/kolibri:0.19.4 qdrant/qdrant:v1.16 ollama/ollama:0.40.16 \
    ghcr.io/berriai/litellm:v1.108.8 eceasy/cli-proxy-api:v8.0.71 \
    ghcr.io/huggingface/text-embeddings-inference:cpu-1.7.2 \
    amir20/dozzle:v10.0 tecnativa/docker-socket-proxy:v0.5.0 \
    mysql:8.0 redis:7-alpine curlimages/curl:8.23.0 python:3.13.18-alpine3.24; do
    remote "docker image rm $image || true"
  done
  remote "rm -rf /opt/project-nomad"
  # The ghcr.io login was added for the private NOMAD image. It is the only consumer.
  if ((EXEC)); then ssh -o BatchMode=yes "$HOST" 'docker logout ghcr.io'; else echo "[dry-run] ds-2: docker logout ghcr.io (user lamaral)"; fi
  ;;
data)
  if ((EXEC)); then
    read -r -p "Type DELETE-NOMAD-DATA to erase /nfs/dockermaster/nomad: " answer
    [[ "$answer" == "DELETE-NOMAD-DATA" ]] || { echo "aborted"; exit 1; }
  fi
  remote "mountpoint -q /nfs/dockermaster && rm -rf /nfs/dockermaster/nomad"
  ;;
secrets)
  for path in secret/homelab/nomad secret/homelab/ghcr; do
    if ((EXEC)); then
      VAULT_ADDR="${VAULT_ADDR:-http://192.168.59.25:8200}" \
        VAULT_TOKEN="$(security find-generic-password -w -s vault-root-token -a "$USER")" \
        vault kv metadata delete "$path"
    else
      echo "[dry-run] vault kv metadata delete $path"
    fi
  done
  ;;
check)
  ssh -o BatchMode=yes "$HOST" '
    echo "containers: $(docker ps -a --format "{{.Names}}" | grep -c "^nomad_")"
    echo "volumes: $(docker volume ls -q | grep -c "^nomad")"
    echo "networks: $(docker network ls --format "{{.Name}}" | grep -c nomad)"
    ls -d /opt/project-nomad /nfs/dockermaster/nomad 2>/dev/null || echo "directories: gone"'
  for name in nomad kiwix kolibri; do
    echo "$name DNS: $(dig +short "$name.d.lcamaral.com" | tr '\n' ' ')"
  done
  ;;
*)
  sed -n '2,10p' "$0"
  exit 2
  ;;
esac
