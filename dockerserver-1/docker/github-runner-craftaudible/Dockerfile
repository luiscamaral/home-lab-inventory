# Image of the CraftAudible LAB runner (stack terraform/portainer/stacks/github-runner-craftaudible.yml).
# Built on dockerserver-1 by .github/workflows/build-craftaudible-runner-image.yml, on a push to main.
# Portainer cannot build a Compose `build:` through its agent (PR #218), so the stack uses this tag.
#
# Same runner version as github-runner.yml. GitHub refuses deprecated runner versions, so bump both
# stacks together, and the tag in the workflow and in the stack.
FROM myoung34/github-runner:2.338.2-ubuntu-noble

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# The Ubuntu packages of the CraftAudible Rust job: audio, GUI test rendering, ffmpeg. socat for the
# loopback forward to MinIO (mbx allows plain http only on loopback).
# hadolint ignore=DL3008
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      build-essential pkg-config socat libasound2-dev ffmpeg libxkbcommon-dev \
      libgtk-3-dev mesa-vulkan-drivers libvulkan1 libwayland-dev libx11-dev \
      libxcursor-dev libxrandr-dev libxi-dev libegl1 libgl1 \
 && rm -rf /var/lib/apt/lists/*

# Rust 1.100.0 with clippy and rustfmt, through rustup-init 1.29.3 (checked by SHA-256).
ENV RUSTUP_HOME=/opt/rust/rustup \
    CARGO_HOME=/opt/rust/cargo \
    PATH=/opt/rust/cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
RUN curl -fsSL -o /tmp/rustup-init https://static.rust-lang.org/rustup/archive/1.29.3/x86_64-unknown-linux-gnu/rustup-init \
 && echo "b1c8cb14e30889e7e2999e6b69e62d9e9b9ffc0f4df8180564d306d9680e6c55  /tmp/rustup-init" | sha256sum -c - \
 && chmod +x /tmp/rustup-init \
 && /tmp/rustup-init -y --no-modify-path --profile minimal --default-toolchain 1.100.0 -c clippy,rustfmt \
 && rm /tmp/rustup-init \
 && rustc --version

# mbx 1.31.0, the shared Cargo build cache (musl build, checked by SHA-256).
RUN curl -fsSL -o /tmp/mbx.tar.gz https://github.com/jdx/mr-boxington/releases/download/v1.31.0/mbx-x86_64-unknown-linux-musl.tar.gz \
 && echo "b2e2f899c1c2c1a8ab296bb929d54ae5cdf0bed0dbc106e811dc0f0761b87f66  /tmp/mbx.tar.gz" | sha256sum -c - \
 && tar xzf /tmp/mbx.tar.gz -C /usr/local/bin mbx \
 && rm /tmp/mbx.tar.gz \
 && mbx --version

COPY craftaudible-entrypoint.sh /usr/local/bin/craftaudible-entrypoint.sh
ENTRYPOINT ["/usr/local/bin/craftaudible-entrypoint.sh"]
CMD ["./bin/Runner.Listener", "run", "--startuptype", "service"]
