# Tracks upstream :latest. Production does not use this image: the deployed stack
# pins linuxserver/calibre:v9.17.0-ls430 (terraform/portainer/stacks/calibre.yml).
# The ls430 tag scored worse in CI (7 fixable high findings vs 2 on :latest, after
# apt-get upgrade): older bundled pebble, dnspython and docker CLI plugins.
FROM linuxserver/calibre:latest

LABEL maintainer="local"

# Pull in the Ubuntu security fixes published since the base image was built.
# The previous "apt upgrade" ran in a build stage that was never copied into the
# final image, so it patched nothing.
# hadolint ignore=DL3008
#
# Drop /usr/bin/pebble (Canonical's Go service manager) from the Ubuntu 26.04
# rootfs. No package owns it, nothing refers to it, and s6-overlay (/init) is
# PID 1. The 2026-12-18 :latest build ships it with Go stdlib 1.27.3, which
# has 6 HIGH CVEs (fixed in 1.27.5) that fail the CI Security Gate.
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/* /usr/bin/pebble /var/lib/pebble

WORKDIR /config

# rmapi (ddvk) was built in a separate stage and copied in. The stage was never
# enabled; see git history if it is needed again.
