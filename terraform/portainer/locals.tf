# ──────────────────────────────────────────────
# Monitoring config strings (Phase 1 + Phase 2 seeds)
#
# These locals render as multi-line strings and are passed into the
# corresponding Portainer stack templatefile() calls (e.g. prometheus.yml.tftpl
# expects ${prometheus_config} and ${objstore_config} template vars).
#
# Two near-identical scrape configs (`_a` / `_b`) — the ONLY difference is
# `external_labels.replica`. Prometheus does NOT support `external_labels`
# via CLI flags; they MUST live in YAML, hence the duplication.
#
# Phase scope:
# - Phase 1: prometheus-1 (replica A) + sidecar-1 + AM-1 + extracted host
#   exporters on ds-1.
# - Phase 2: prometheus-2 + AM-2 on the NAS.
# - Phase 3: fills the rest of the exporters.
# Targets that don't exist yet sit in the scrape config from day 1
# (Prometheus marks them up=0 until they land — better than churning the
# config on every phase).
#
# Editing protocol: edit once for each replica (yes, both blocks). The
# `replica:` line is the ONLY intended divergence between them. Run
# `terraform fmt` and YAML-lint each EOT body before commit.
#
# Source-of-truth references:
#   generated/prometheus-thanos-monitoring/06-dashboards-and-alerting.md
#   generated/prometheus-thanos-monitoring/RECON-FINDINGS.md
# ──────────────────────────────────────────────

locals {
  # ──────────────────────────────────────────────
  # prometheus.yml — replica A (prometheus-1 on ds-1)
  # ──────────────────────────────────────────────
  prometheus_scrape_config_a = <<-EOT
    global:
      scrape_interval: 15s
      evaluation_interval: 15s
      external_labels:
        cluster: homelab
        replica: A
        region: local

    rule_files:
      - /etc/prometheus/rules/*.yml

    alerting:
      alertmanagers:
        - scheme: http
          static_configs:
            - targets:
                # alertmanager-1 — Phase 1, ds-1 macvlan
                - 192.168.59.27:9093
                # alertmanager-2 — Phase 2, NAS home-net (up=0 until Phase 2)
                - 192.168.4.238:9093

    scrape_configs:
      # ── Prometheus self-scrape ──────────────────────────────────────
      - job_name: prometheus
        static_configs:
          - targets:
              - 192.168.59.19:9090
            labels:
              instance: prometheus-1
          - targets:
              - 192.168.4.237:9090
            labels:
              instance: prometheus-2

      # ── node_exporter — host metrics ────────────────────────────────
      # Phase 1 deploys node-exporter on ds-1 only. ds-2/dockermaster/NAS
      # land in Phase 3; listed now so the config doesn't churn (up=0 OK).
      - job_name: node
        static_configs:
          - targets: [192.168.48.45:9100]
            labels: { instance: ds-1 }
          - targets: [192.168.48.46:9100]
            labels: { instance: ds-2 }
          - targets: [192.168.48.44:9100]
            labels: { instance: dockermaster }
          - targets: [192.168.0.50:9100]
            labels: { instance: nas }
          - targets: [192.168.4.1:9100]
            labels: { instance: pfsense }
          - targets: [192.168.7.11:9100]
            labels: { instance: proxmox }

      # ── wifi-probe — ESP32-C5 per-room WiFi probes via OTLP collector ──
      # Probes PUSH OTLP/HTTP to the otel-collector (192.168.59.46:4318); it
      # caches each series for 30m (metric_expiration) and serves them on :8889.
      # Scraping the collector instead of the probes directly bridges the
      # band-switch dark windows — the radio is single-band, so a direct
      # :9100 scrape misses whichever band is off-air at scrape time (the
      # success-matrix gaps). honor_labels keeps the collector's
      # room/instance/job labels (mapped from the OTLP resource attrs:
      # service.name=wifi-probe, room=<location>). See otelcol_config below.
      - job_name: wifi-probe
        scrape_interval: 30s
        scrape_timeout: 15s
        metrics_path: /metrics
        honor_labels: true
        static_configs:
          - targets: [192.168.59.46:8889]

      # ── otel-collector — self-telemetry for the wifi-probe push pipeline ──
      - job_name: otel-collector
        static_configs:
          - targets: [192.168.59.46:8888]
            labels: { instance: otel-collector }

      # ── cadvisor — container metrics ────────────────────────────────
      - job_name: cadvisor
        static_configs:
          - targets: [192.168.48.45:8080]
            labels: { instance: ds-1 }
          - targets: [192.168.48.46:8080]
            labels: { instance: ds-2 }
          - targets: [192.168.48.44:8080]
            labels: { instance: dockermaster }
          - targets: [192.168.0.50:8080]
            labels: { instance: nas }

      # ── snmp_exporter — pfSense (T0) ────────────────────────────────
      # Target is pfSense's docker-servers gateway IP (192.168.48.1)
      # reachable from snmp-exporter on docker-servers-net. The
      # `auth` param selects the pfsense_v2 auth block in snmp.yml
      # (community string from Vault secret/homelab/pfsense/snmp).
      # Original target `pfsense1.srv.lcamaral.com` was NXDOMAIN —
      # switched to IP to avoid DNS dependency inside the container.
      - job_name: snmp-pfsense
        # 2026-05-27: bumped scrape_timeout 10s → 30s after Thanos
        # anomaly scan showed 36 short flaps over 12 h. pfSense's
        # bsnmpd is slow under real scrape pressure (single-threaded,
        # FreeBSD-base implementation; not net-snmp). Scrape walks
        # all of mibII + pf MIB + IF-MIB; 10 s was tight at the 95th
        # percentile.
        scrape_interval: 60s
        scrape_timeout: 30s
        metrics_path: /snmp
        params:
          module: [pfsense]
          auth: [pfsense_v2]
        static_configs:
          - targets:
              - 192.168.48.1
            labels:
              instance: pfsense
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - target_label: __address__
            replacement: 192.168.59.29:9116

      # ── snmp_exporter — switch24a (TL-SG3428X core switch) ─────────
      # Added 2026-11-16 to track receive errors on Te1/0/25 (AP-2.5G
      # switch) and Te1/0/27 (pfSense ix0). IF-MIB only; RMON and
      # EtherLike are not supported by this switch. The `switch24a_v2`
      # auth lives in the second snmp-exporter config file. The path to
      # 192.168.32.39 (ADMIN) is routed through pfSense, so an ix0
      # outage also shows up here as a scrape gap.
      - job_name: snmp-switch24a
        scrape_interval: 30s
        scrape_timeout: 20s
        metrics_path: /snmp
        params:
          module: [switch24a]
          auth: [switch24a_v2]
        static_configs:
          - targets:
              - 192.168.32.39
            labels:
              instance: switch24a
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - target_label: __address__
            replacement: 192.168.59.29:9116

      # ── Thanos self-scrape (sidecar-1+2, query, store-gw, compact, rule) ─
      - job_name: thanos
        static_configs:
          - targets: [192.168.59.20:10902]
            labels: { instance: thanos-sidecar-1 }
          - targets: [192.168.4.239:10902]
            labels: { instance: thanos-sidecar-2 }
          - targets: [192.168.59.21:10902]
            labels: { instance: thanos-store-gw }
          - targets: [192.168.59.26:10902]
            labels: { instance: thanos-query }
          - targets: [192.168.59.51:10902]
            labels: { instance: thanos-compact }
          - targets: [192.168.59.52:10902]
            labels: { instance: thanos-rule }

      # ── Alertmanager HA pair self-scrape ────────────────────────────
      # Both AMs are alert *receivers* (see alerting block above) but
      # were never scraped → no visibility into notification failures,
      # gossip cluster health, or active-silence count.
      # Endpoints verified 2026-05-07: both expose alertmanager_*
      # metrics on /metrics with no auth.
      - job_name: alertmanager
        metrics_path: /metrics
        static_configs:
          - targets: [192.168.59.27:9093]
            labels: { instance: alertmanager-1 }
          - targets: [192.168.4.238:9093]
            labels: { instance: alertmanager-2 }

      # ── karma — Alertmanager dashboard UI (prymitive/karma) ─────────
      # Exposes `karma_alertmanager_up{}`, `karma_alertmanager_errors_total{}`,
      # `karma_collect_cycles_total{}`, `karma_collected_alerts_count{}` —
      # tells us if karma can talk to AM and how many alerts/groups it
      # sees. Useful as an indirect AM-API healthcheck.
      - job_name: karma
        metrics_path: /metrics
        static_configs:
          - targets: [192.168.59.47:8080]
            labels: { instance: karma }

      # ── Phase 3a: Vault (3-node Raft cluster) ───────────────────────
      # Listener is plain HTTP on the macvlan IP (TLS terminates at
      # nginx-rproxy). Requires `telemetry.unauthenticated_metrics_access
      # = true` in each node's config.hcl — see PHASE-3a stack edits.
      # Followers 307-redirect /v1/sys/metrics by default unless the
      # unauth-metrics flag is set; without it, we'd need a token AND
      # `prometheus.honor_redirects` cleverness.
      - job_name: vault
        scheme: http
        metrics_path: /v1/sys/metrics
        params:
          format: [prometheus]
        static_configs:
          - targets: [192.168.59.25:8200]
            labels: { instance: vault-1 }
          - targets: [192.168.59.9:8200]
            labels: { instance: vault-2 }
          - targets: [192.168.59.15:8200]
            labels: { instance: vault-3 }

      # ── Phase 3a: Keycloak (Quarkus management interface, port 9000) ─
      # KC_METRICS_ENABLED=true exposes /metrics on the management port.
      # See PHASE-3a stack edits to keycloak.yml + keycloak-2.yml.
      - job_name: keycloak
        metrics_path: /metrics
        static_configs:
          - targets: [192.168.59.13:9000]
            labels: { instance: keycloak-1 }
          - targets: [192.168.59.43:9000]
            labels: { instance: keycloak-2 }

      # ── Phase 3a: MinIO cluster metrics (v2 endpoint) ───────────────
      # Bearer JWT auth — generated from a dedicated `metrics` svcacct
      # (DECISIONS.md Phase 3 lock). The JWT itself comes from
      # `mc admin prometheus generate ALIAS metrics-svcacct` and rotates
      # whenever that svcacct does.
      # TODO: bearer JWT setup — Prometheus expects the file at
      # /etc/prometheus/tokens/minio_jwt. Two options:
      #   (a) bind-mount a static file generated out of band
      #   (b) Vault-agent sidecar that templates it
      # Until either is wired, this job will scrape with no auth and
      # fail with 401 — acceptable until plumbing lands.
      - job_name: minio
        metrics_path: /minio/v2/metrics/cluster
        bearer_token_file: /etc/prometheus/tokens/minio_jwt
        static_configs:
          - targets: [192.168.59.17:9000]
            labels: { instance: minio-1 }
          - targets: [192.168.59.37:9000]
            labels: { instance: minio-2 }

      # ── Phase 3a: Cloudflared tunnel replicas ───────────────────────
      # Each cloudflared exposes /metrics on :9080 (set via the
      # `--metrics 0.0.0.0:9080` flag in the existing command line).
      # The container is bridge-only by default; we dual-home each
      # replica onto docker-servers-net at the IPs below — see
      # PHASE-3a stack edits to cloudflare-tunnel{,-2,-3}.yml.
      - job_name: cloudflared
        metrics_path: /metrics
        static_configs:
          - targets: [192.168.59.30:9080]
            labels: { instance: cloudflare-tunnel-1 }
          - targets: [192.168.59.31:9080]
            labels: { instance: cloudflare-tunnel-2 }
          - targets: [192.168.59.32:9080]
            labels: { instance: cloudflare-tunnel-3 }

      # ── Phase 3a: Docker registry (debug HTTP listener) ─────────────
      # Registry exposes /metrics on the debug listener (default :5001)
      # only when `http.debug.addr=:5001` + `http.debug.prometheus.enabled=true`
      # are set in /etc/docker/registry/config.yml on the host.
      # TODO: ssh dockermaster, edit
      #   /nfs/dockermaster/docker/registry/config.yml
      # to add the http.debug block (see
      # https://distribution.github.io/distribution/about/configuration/#http
      # for syntax), then `docker compose restart` the registry stack.
      # Until that lands the target will be up=0 (port closed); this is
      # documented and acceptable.
      - job_name: registry
        metrics_path: /metrics
        static_configs:
          - targets: [192.168.59.16:5001]
            labels: { instance: registry-1 }

      # Zot registry (successor to registry:2). /metrics is on the main
      # listener; anonymous read is allowed for metrics in zot-config.json.
      - job_name: zot
        metrics_path: /metrics
        static_configs:
          - targets: [192.168.59.5:5000]
            labels: { instance: zot-1 }

      # zot-meta-backup sidecar (shares zot's network namespace): last backup time, size, txid.
      - job_name: zot-meta-backup
        metrics_path: /metrics
        static_configs:
          - targets: [192.168.59.5:9199]
            labels: { instance: zot-1 }

      # ── Phase 3a: Watchtower (HTTP API on :8080) ────────────────────
      # WATCHTOWER_HTTP_API_METRICS=true (already set) exposes /v1/metrics
      # behind the same bearer token as the update-trigger API. Two
      # replicas: dm + ds-1 (per stacks.tf watchtower + watchtower_dm).
      # The container is bridge-only by default; we dual-home onto
      # docker-servers-net at the IPs below — see PHASE-3a stack edit
      # to watchtower.yml.
      # TODO: bearer token wiring — same pattern as MinIO. Token lives
      # in Vault at secret/homelab/watchtower (key: api_token). For now
      # use a bearer_token_file at /etc/prometheus/tokens/watchtower
      # populated out of band; long-term Vault-agent sidecar.
      # 2026-12-05: watchtower-dm has no macvlan IP any more. Its old IP
      # 192.168.59.33 is also ds-1's host shim (server-net-shim), so scrapes
      # reached ds-1's Portainer agent. It is now published on dockermaster's
      # LAN address 192.168.48.44:18080 (see stacks/watchtower-dm.yml).
      - job_name: watchtower
        metrics_path: /v1/metrics
        bearer_token_file: /etc/prometheus/tokens/watchtower
        static_configs:
          - targets: [192.168.48.44:18080]
            labels: { instance: watchtower-dm }
          - targets: [192.168.59.36:8080]
            labels: { instance: watchtower-ds1 }

      # ── Phase 3h: blackbox_exporter probes ──────────────────────────
      # T4 cadence (60s) per DECISIONS.md Q2; ssl-expiry only every 5m.
      # Targets discovered from JSON files mounted under
      # /etc/prometheus/blackbox-targets/ via docker `configs:` (see
      # prometheus.yml.tftpl). The relabel chain rewrites __address__
      # to the blackbox service so the actual scrape goes to the prober,
      # while `instance` remains the human-readable target.
      - job_name: blackbox-http
        scrape_interval: 60s
        metrics_path: /probe
        params:
          module: [http_2xx]
        file_sd_configs:
          - files: ['/etc/prometheus/blackbox-targets/http-targets.json']
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - source_labels: [__param_target]
            target_label: instance
          - target_label: __address__
            replacement: 192.168.59.45:9115

      # 2026-05-27: probe every nginx-rproxy upstream so 502/503/504
      # (upstream-unreachable) and TLS-handshake failures surface within
      # one scrape interval. Target list auto-derived from vhost.d/
      # via fileset() in locals.tf — adding a new vhost auto-creates a
      # probe. The http_rproxy_alive module accepts 200/30x/401/403 as
      # "healthy" (service responded; may need auth).
      - job_name: blackbox-rproxy
        scrape_interval: 30s
        metrics_path: /probe
        params:
          module: [http_rproxy_alive]
        file_sd_configs:
          - files: ['/etc/prometheus/blackbox-targets/rproxy-targets.json']
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - source_labels: [__param_target]
            target_label: instance
          - target_label: __address__
            replacement: 192.168.59.45:9115

      - job_name: blackbox-icmp
        scrape_interval: 60s
        metrics_path: /probe
        params:
          module: [icmp]
        file_sd_configs:
          - files: ['/etc/prometheus/blackbox-targets/icmp-targets.json']
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - source_labels: [__param_target]
            target_label: instance
          - target_label: __address__
            replacement: 192.168.59.45:9115

      - job_name: blackbox-ssl
        # Cert expiry — alerts fire on days remaining; 5m sampling is plenty.
        scrape_interval: 5m
        metrics_path: /probe
        params:
          module: [ssl_expiry]
        file_sd_configs:
          - files: ['/etc/prometheus/blackbox-targets/ssl-targets.json']
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - source_labels: [__param_target]
            target_label: instance
          - target_label: __address__
            replacement: 192.168.59.45:9115

      - job_name: blackbox-dns
        scrape_interval: 60s
        metrics_path: /probe
        params:
          module: [dns_lcamaral]
        file_sd_configs:
          - files: ['/etc/prometheus/blackbox-targets/dns-targets.json']
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - source_labels: [__param_target]
            target_label: instance
          - target_label: __address__
            replacement: 192.168.59.45:9115

      # ── Phase 3c: pve-exporter — Proxmox VE node metrics ────────────
      # Same __param_target rewrite pattern as snmp-exporter and blackbox:
      # scrape targets are PVE nodes, but __address__ gets relabeled to
      # the pve-exporter (192.168.59.35:9221) so it walks the API on
      # Prometheus's behalf. 30s cadence — PVE state doesn't change fast
      # enough to warrant 15s, and the API call is non-trivial.
      - job_name: pve
        scrape_interval: 30s
        metrics_path: /pve
        params:
          target: [192.168.7.11]
        static_configs:
          - targets:
              - 192.168.7.11
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - source_labels: [__param_target]
            target_label: instance
          - target_label: __address__
            replacement: 192.168.59.35:9221

      # ── Phase 3d: Home Assistant /api/prometheus ────────────────────
      # T3 cadence (60s) per DECISIONS.md Q2 — HA exposes one metric per
      # entity per state, which gets large fast. Bearer token comes from
      # the dedicated `prometheus-scrape` user (DECISIONS.md Q8); rendered
      # to /etc/prometheus/tokens/ha_token via docker `configs:` (see
      # prometheus.yml.tftpl). The reverse-proxy origin cert is for
      # *.home.lcamaral.com — hostname matches but skip-verify keeps the
      # cert-rotation blast-radius off the scrape config.
      # Permissive cardinality per DECISIONS.md Phase 3 lock: drop only
      # the four obvious-noise classes below; refine after first scrape.
      - job_name: home-assistant
        scrape_interval: 60s
        metrics_path: /api/prometheus
        scheme: https
        tls_config:
          insecure_skip_verify: true
        authorization:
          type: Bearer
          credentials_file: /etc/prometheus/tokens/ha_token
        static_configs:
          - targets: ['ha.home.lcamaral.com']
            labels:
              instance: home-assistant
        metric_relabel_configs:
          - source_labels: [__name__]
            regex: 'sun_.*|update_.*|weather_.*|.*_diagnostics$'
            action: drop

      # ── Phase 3e: pihole-exporter (3 instances) ─────────────────────
      # T2 cadence (30s) — eko/pihole-exporter shape is small (~50 series
      # per instance) so the per-pihole INTERVAL=30s on the exporter side
      # is the real budget; Prometheus scrape can match.
      # IPs:
      #   192.168.59.41  pihole-exporter-1 (dm)   → pihole-1 (LXC 192.168.100.254)
      #   192.168.59.42  pihole-exporter-2 (ds-1) → pihole-2 (192.168.59.50)
      #   192.168.4.240  pihole-exporter-3 (NAS)  → pihole-3 (192.168.4.236)
      - job_name: pihole
        scrape_interval: 30s
        static_configs:
          - targets: ['192.168.59.41:9666']
            labels:
              instance: pihole-1
          - targets: ['192.168.59.42:9666']
            labels:
              instance: pihole-2
          - targets: ['192.168.4.240:9666']
            labels:
              instance: pihole-3

      # ── postgres_exporter — keycloak-db pair + postgres-rundeck ─────
      # Per-DB exporters give each repmgr node its own pg_stat_replication
      # view perspective (memory: feedback_container_health_vs_process —
      # captured the case where keycloak-db-0 ran 5d "healthy" with
      # zombie processes; per-node visibility prevents that).
      - job_name: postgres
        static_configs:
          - targets: ['192.168.59.55:9187']
            labels: { instance: keycloak-db-0 }
          - targets: ['192.168.59.56:9187']
            labels: { instance: keycloak-db-1 }
          - targets: ['192.168.59.57:9187']
            labels: { instance: postgres-rundeck }

      # ── nginx-prometheus-exporter — rproxy throughput / connection
      # saturation. Scrapes nginx stub_status via shared bridge network.
      - job_name: nginx
        static_configs:
          - targets: ['192.168.59.58:9113']
            labels: { instance: nginx-rproxy }

      # ── Phase 3f: Rundeck (no scrape — see note) ────────────────────
      # Rundeck OSS 5.x exposes Dropwizard metrics at /metrics/metrics
      # but gates that endpoint behind session-cookie auth — it does
      # NOT accept the API bearer token. The /api/<v>/metrics/metrics
      # path that older Rundeck versions used returns 404. So our
      # original `bearer_token_file` scrape can't be made to work
      # without installing the third-party rundeck-prometheus-plugin.
      # Coverage gap is small: blackbox-tcp already probes :4440 for
      # liveness, and the API token (Vault `api_token`) is preserved
      # for ad-hoc CLI use. Re-enable this job once the plugin lands.
      # The connector exposes /metrics natively (TWINGATE_METRICS_PORT
      # set in twingate-a.yml / twingate-b.yml) but binds [::]:9999 and
      # our macvlan has IPv6 fully unloaded, so the listener never
      # comes up. Connector itself stays Online. Re-enable this job the
      # day docker-servers-net gets IPv6 (or we move the connector to a
      # dual-stack bridge). Coverage gap is small — connector state
      # changes rarely and the blackbox-tcp probe already covers
      # control-plane reachability.

      # ── Phase 3f: blackbox TCP probes ───────────────────────────────
      # TCP-handshake-only probes for services with no native metrics
      # (FreeSWITCH SIP 5060, RustDesk hbbs/hbbr, Portainer 9443 etc.).
      # Same relabel chain as the other blackbox-* jobs: __param_target
      # carries the host:port from file_sd, __address__ is rewritten to
      # the blackbox-exporter so the actual scrape goes to the prober,
      # `instance` keeps the human-readable target.
      - job_name: blackbox-tcp
        scrape_interval: 60s
        metrics_path: /probe
        params:
          module: [tcp_connect]
        file_sd_configs:
          - files: ['/etc/prometheus/blackbox-targets/tcp-targets.json']
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - source_labels: [__param_target]
            target_label: instance
          - target_label: __address__
            replacement: 192.168.59.45:9115
  EOT

  # ──────────────────────────────────────────────
  # prometheus.yml — replica B (prometheus-2 on NAS)
  # ──────────────────────────────────────────────
  prometheus_scrape_config_b = <<-EOT
    global:
      scrape_interval: 15s
      evaluation_interval: 15s
      external_labels:
        cluster: homelab
        replica: B
        region: local

    rule_files:
      - /etc/prometheus/rules/*.yml

    alerting:
      alertmanagers:
        - scheme: http
          static_configs:
            - targets:
                - 192.168.59.27:9093
                - 192.168.4.238:9093

    scrape_configs:
      - job_name: prometheus
        static_configs:
          - targets: [192.168.59.19:9090]
            labels: { instance: prometheus-1 }
          - targets: [192.168.4.237:9090]
            labels: { instance: prometheus-2 }

      - job_name: node
        static_configs:
          - targets: [192.168.48.45:9100]
            labels: { instance: ds-1 }
          - targets: [192.168.48.46:9100]
            labels: { instance: ds-2 }
          - targets: [192.168.48.44:9100]
            labels: { instance: dockermaster }
          - targets: [192.168.0.50:9100]
            labels: { instance: nas }
          - targets: [192.168.4.1:9100]
            labels: { instance: pfsense }
          - targets: [192.168.7.11:9100]
            labels: { instance: proxmox }

      # ── wifi-probe — ESP32-C5 per-room WiFi probes via OTLP collector ──
      # Probes PUSH OTLP/HTTP to the otel-collector (192.168.59.46:4318); it
      # caches each series for 30m (metric_expiration) and serves them on :8889.
      # Scraping the collector instead of the probes directly bridges the
      # band-switch dark windows — the radio is single-band, so a direct
      # :9100 scrape misses whichever band is off-air at scrape time (the
      # success-matrix gaps). honor_labels keeps the collector's
      # room/instance/job labels (mapped from the OTLP resource attrs:
      # service.name=wifi-probe, room=<location>). See otelcol_config below.
      - job_name: wifi-probe
        scrape_interval: 30s
        scrape_timeout: 15s
        metrics_path: /metrics
        honor_labels: true
        static_configs:
          - targets: [192.168.59.46:8889]

      # ── otel-collector — self-telemetry for the wifi-probe push pipeline ──
      - job_name: otel-collector
        static_configs:
          - targets: [192.168.59.46:8888]
            labels: { instance: otel-collector }

      - job_name: cadvisor
        static_configs:
          - targets: [192.168.48.45:8080]
            labels: { instance: ds-1 }
          - targets: [192.168.48.46:8080]
            labels: { instance: ds-2 }
          - targets: [192.168.48.44:8080]
            labels: { instance: dockermaster }
          - targets: [192.168.0.50:8080]
            labels: { instance: nas }

      - job_name: snmp-pfsense
        # 2026-05-27: bumped scrape_timeout 10s → 30s after Thanos
        # anomaly scan showed 36 short flaps over 12 h. pfSense's
        # bsnmpd is slow under real scrape pressure (single-threaded,
        # FreeBSD-base implementation; not net-snmp). Scrape walks
        # all of mibII + pf MIB + IF-MIB; 10 s was tight at the 95th
        # percentile.
        scrape_interval: 60s
        scrape_timeout: 30s
        metrics_path: /snmp
        params:
          module: [pfsense]
          auth: [pfsense_v2]
        static_configs:
          - targets:
              - 192.168.48.1
            labels:
              instance: pfsense
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - target_label: __address__
            replacement: 192.168.59.29:9116

      - job_name: snmp-switch24a
        scrape_interval: 30s
        scrape_timeout: 20s
        metrics_path: /snmp
        params:
          module: [switch24a]
          auth: [switch24a_v2]
        static_configs:
          - targets:
              - 192.168.32.39
            labels:
              instance: switch24a
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - target_label: __address__
            replacement: 192.168.59.29:9116

      - job_name: thanos
        static_configs:
          - targets: [192.168.59.20:10902]
            labels: { instance: thanos-sidecar-1 }
          - targets: [192.168.4.239:10902]
            labels: { instance: thanos-sidecar-2 }
          - targets: [192.168.59.21:10902]
            labels: { instance: thanos-store-gw }
          - targets: [192.168.59.26:10902]
            labels: { instance: thanos-query }

      # ── Alertmanager HA pair self-scrape ────────────────────────────
      # Mirror of replica-A job. See replica-A comment for context.
      - job_name: alertmanager
        metrics_path: /metrics
        static_configs:
          - targets: [192.168.59.27:9093]
            labels: { instance: alertmanager-1 }
          - targets: [192.168.4.238:9093]
            labels: { instance: alertmanager-2 }

      # ── karma — Alertmanager dashboard UI (prymitive/karma) ─────────
      # Exposes `karma_alertmanager_up{}`, `karma_alertmanager_errors_total{}`,
      # `karma_collect_cycles_total{}`, `karma_collected_alerts_count{}` —
      # tells us if karma can talk to AM and how many alerts/groups it
      # sees. Useful as an indirect AM-API healthcheck.
      - job_name: karma
        metrics_path: /metrics
        static_configs:
          - targets: [192.168.59.47:8080]
            labels: { instance: karma }

      # ── Phase 3a: Vault (3-node Raft cluster) ───────────────────────
      # Mirror of replica-A job. See replica-A comment for context.
      - job_name: vault
        scheme: http
        metrics_path: /v1/sys/metrics
        params:
          format: [prometheus]
        static_configs:
          - targets: [192.168.59.25:8200]
            labels: { instance: vault-1 }
          - targets: [192.168.59.9:8200]
            labels: { instance: vault-2 }
          - targets: [192.168.59.15:8200]
            labels: { instance: vault-3 }

      # ── Phase 3a: Keycloak (Quarkus management interface, port 9000) ─
      - job_name: keycloak
        metrics_path: /metrics
        static_configs:
          - targets: [192.168.59.13:9000]
            labels: { instance: keycloak-1 }
          - targets: [192.168.59.43:9000]
            labels: { instance: keycloak-2 }

      # ── Phase 3a: MinIO cluster metrics (v2 endpoint) ───────────────
      # TODO: bearer JWT setup — see replica-A comment.
      - job_name: minio
        metrics_path: /minio/v2/metrics/cluster
        bearer_token_file: /etc/prometheus/tokens/minio_jwt
        static_configs:
          - targets: [192.168.59.17:9000]
            labels: { instance: minio-1 }
          - targets: [192.168.59.37:9000]
            labels: { instance: minio-2 }

      # ── Phase 3a: Cloudflared tunnel replicas ───────────────────────
      - job_name: cloudflared
        metrics_path: /metrics
        static_configs:
          - targets: [192.168.59.30:9080]
            labels: { instance: cloudflare-tunnel-1 }
          - targets: [192.168.59.31:9080]
            labels: { instance: cloudflare-tunnel-2 }
          - targets: [192.168.59.32:9080]
            labels: { instance: cloudflare-tunnel-3 }

      # ── Phase 3a: Docker registry (debug HTTP listener) ─────────────
      # TODO: enable http.debug on host config.yml — see replica-A.
      - job_name: registry
        metrics_path: /metrics
        static_configs:
          - targets: [192.168.59.16:5001]
            labels: { instance: registry-1 }

      # Zot registry — see replica-A comment.
      - job_name: zot
        metrics_path: /metrics
        static_configs:
          - targets: [192.168.59.5:5000]
            labels: { instance: zot-1 }

      # zot-meta-backup sidecar (shares zot's network namespace): last backup time, size, txid.
      - job_name: zot-meta-backup
        metrics_path: /metrics
        static_configs:
          - targets: [192.168.59.5:9199]
            labels: { instance: zot-1 }

      # ── Phase 3a: Watchtower (HTTP API on :8080) ────────────────────
      # TODO: bearer token wiring — see replica-A comment.
      # watchtower-dm: dockermaster LAN address, see replica-A comment.
      - job_name: watchtower
        metrics_path: /v1/metrics
        bearer_token_file: /etc/prometheus/tokens/watchtower
        static_configs:
          - targets: [192.168.48.44:18080]
            labels: { instance: watchtower-dm }
          - targets: [192.168.59.36:8080]
            labels: { instance: watchtower-ds1 }

      # ── Phase 3h: blackbox_exporter probes ──────────────────────────
      # Mirror of replica-A jobs. See replica-A comments for context.
      - job_name: blackbox-http
        scrape_interval: 60s
        metrics_path: /probe
        params:
          module: [http_2xx]
        file_sd_configs:
          - files: ['/etc/prometheus/blackbox-targets/http-targets.json']
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - source_labels: [__param_target]
            target_label: instance
          - target_label: __address__
            replacement: 192.168.59.45:9115

      # 2026-05-27: probe every nginx-rproxy upstream so 502/503/504
      # (upstream-unreachable) and TLS-handshake failures surface within
      # one scrape interval. Target list auto-derived from vhost.d/
      # via fileset() in locals.tf — adding a new vhost auto-creates a
      # probe. The http_rproxy_alive module accepts 200/30x/401/403 as
      # "healthy" (service responded; may need auth).
      - job_name: blackbox-rproxy
        scrape_interval: 30s
        metrics_path: /probe
        params:
          module: [http_rproxy_alive]
        file_sd_configs:
          - files: ['/etc/prometheus/blackbox-targets/rproxy-targets.json']
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - source_labels: [__param_target]
            target_label: instance
          - target_label: __address__
            replacement: 192.168.59.45:9115

      - job_name: blackbox-icmp
        scrape_interval: 60s
        metrics_path: /probe
        params:
          module: [icmp]
        file_sd_configs:
          - files: ['/etc/prometheus/blackbox-targets/icmp-targets.json']
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - source_labels: [__param_target]
            target_label: instance
          - target_label: __address__
            replacement: 192.168.59.45:9115

      - job_name: blackbox-ssl
        scrape_interval: 5m
        metrics_path: /probe
        params:
          module: [ssl_expiry]
        file_sd_configs:
          - files: ['/etc/prometheus/blackbox-targets/ssl-targets.json']
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - source_labels: [__param_target]
            target_label: instance
          - target_label: __address__
            replacement: 192.168.59.45:9115

      - job_name: blackbox-dns
        scrape_interval: 60s
        metrics_path: /probe
        params:
          module: [dns_lcamaral]
        file_sd_configs:
          - files: ['/etc/prometheus/blackbox-targets/dns-targets.json']
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - source_labels: [__param_target]
            target_label: instance
          - target_label: __address__
            replacement: 192.168.59.45:9115

      # ── Phase 3c: pve-exporter — Proxmox VE node metrics ────────────
      # Mirror of replica-A job; exporter runs on dockermaster macvlan.
      - job_name: pve
        scrape_interval: 30s
        metrics_path: /pve
        params:
          target: [192.168.7.11]
        static_configs:
          - targets:
              - 192.168.7.11
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - source_labels: [__param_target]
            target_label: instance
          - target_label: __address__
            replacement: 192.168.59.35:9221

      # ── Phase 3d: Home Assistant /api/prometheus ────────────────────
      # Mirror of replica-A job. See replica-A comment for context.
      - job_name: home-assistant
        scrape_interval: 60s
        metrics_path: /api/prometheus
        scheme: https
        tls_config:
          insecure_skip_verify: true
        authorization:
          type: Bearer
          credentials_file: /etc/prometheus/tokens/ha_token
        static_configs:
          - targets: ['ha.home.lcamaral.com']
            labels:
              instance: home-assistant
        metric_relabel_configs:
          - source_labels: [__name__]
            regex: 'sun_.*|update_.*|weather_.*|.*_diagnostics$'
            action: drop

      # ── Phase 3e: pihole-exporter (3 instances) ─────────────────────
      # Mirror of replica-A job. See replica-A comment for context.
      - job_name: pihole
        scrape_interval: 30s
        static_configs:
          - targets: ['192.168.59.41:9666']
            labels:
              instance: pihole-1
          - targets: ['192.168.59.42:9666']
            labels:
              instance: pihole-2
          - targets: ['192.168.4.240:9666']
            labels:
              instance: pihole-3

      # ── postgres_exporter — keycloak-db pair + postgres-rundeck ─────
      # Mirror of replica-A job. See replica-A comment for context.
      - job_name: postgres
        static_configs:
          - targets: ['192.168.59.55:9187']
            labels: { instance: keycloak-db-0 }
          - targets: ['192.168.59.56:9187']
            labels: { instance: keycloak-db-1 }
          - targets: ['192.168.59.57:9187']
            labels: { instance: postgres-rundeck }

      # ── nginx-prometheus-exporter — mirror of replica-A.
      - job_name: nginx
        static_configs:
          - targets: ['192.168.59.58:9113']
            labels: { instance: nginx-rproxy }

      # ── Phase 3f: Rundeck (no scrape — see replica-A note) ──────────

      # ── Phase 3f: blackbox TCP probes ───────────────────────────────
      # Mirror of replica-A job. See replica-A comment for context.
      - job_name: blackbox-tcp
        scrape_interval: 60s
        metrics_path: /probe
        params:
          module: [tcp_connect]
        file_sd_configs:
          - files: ['/etc/prometheus/blackbox-targets/tcp-targets.json']
        relabel_configs:
          - source_labels: [__address__]
            target_label: __param_target
          - source_labels: [__param_target]
            target_label: instance
          - target_label: __address__
            replacement: 192.168.59.45:9115
  EOT

  # ──────────────────────────────────────────────
  # alertmanager.yml — routing tree from 06-dashboards-and-alerting.md
  #
  # critical + warning → BOTH email (luiscamaral+homelab@gmail.com via the
  # internal postfix-relay, no auth) AND Telegram (bot_token/chat_id from
  # Vault secret/homelab/telegram/alertmanager; AM reaches api.telegram.org
  # over its docker-servers-net egress). `info` is a black-hole (log-only) so
  # rule files can use `severity=info` for debugging without spamming.
  # ──────────────────────────────────────────────
  alertmanager_config = <<-EOT
    global:
      smtp_smarthost: postfix-relay.d.lcamaral.com:25
      smtp_from: 'alertmanager@lcamaral.com'
      smtp_require_tls: false

    route:
      receiver: default
      group_by: [alertname, cluster]
      group_wait: 30s
      group_interval: 5m
      repeat_interval: 24h
      routes:
        - matchers:
            - severity="critical"
          receiver: email-critical
          group_wait: 10s
          repeat_interval: 4h
          continue: false
        - matchers:
            - severity="warning"
          receiver: email-warning
          group_interval: 15m
          repeat_interval: 24h
        - matchers:
            - severity="info"
          receiver: log-only

    receivers:
      - name: default
        email_configs:
          - to: 'luiscamaral+homelab@gmail.com'
            send_resolved: true
            headers:
              Subject: '[ALERT] {{ .CommonLabels.alertname }} on {{ .CommonLabels.instance }}'
        telegram_configs:
          - bot_token: '${data.vault_kv_secret_v2.telegram.data["bot_token"]}'
            chat_id: ${data.vault_kv_secret_v2.telegram.data["chat_id"]}
            api_url: 'https://api.telegram.org'
            parse_mode: ''
            send_resolved: true
            message: |-
              [{{ .Status | toUpper }}] {{ .CommonLabels.alertname }}
              {{ range .Alerts }}- {{ .Annotations.summary }}
              {{ end }}

      - name: email-critical
        email_configs:
          - to: 'luiscamaral+homelab@gmail.com'
            send_resolved: true
            headers:
              Subject: '[CRIT] {{ .CommonLabels.alertname }}'
        telegram_configs:
          - bot_token: '${data.vault_kv_secret_v2.telegram.data["bot_token"]}'
            chat_id: ${data.vault_kv_secret_v2.telegram.data["chat_id"]}
            api_url: 'https://api.telegram.org'
            parse_mode: ''
            send_resolved: true
            message: |-
              🔴 [CRIT] {{ .CommonLabels.alertname }}
              {{ range .Alerts }}- {{ .Annotations.summary }}
              {{ end }}

      - name: email-warning
        email_configs:
          - to: 'luiscamaral+homelab@gmail.com'
            send_resolved: true
            headers:
              Subject: '[WARN] {{ .CommonLabels.alertname }}'
        telegram_configs:
          - bot_token: '${data.vault_kv_secret_v2.telegram.data["bot_token"]}'
            chat_id: ${data.vault_kv_secret_v2.telegram.data["chat_id"]}
            api_url: 'https://api.telegram.org'
            parse_mode: ''
            send_resolved: true
            message: |-
              🟡 [WARN] {{ .CommonLabels.alertname }}
              {{ range .Alerts }}- {{ .Annotations.summary }}
              {{ end }}

      - name: log-only
  EOT

  # ──────────────────────────────────────────────
  # blackbox_exporter — Phase 3h
  #
  # blackbox.yml module library used by the `blackbox-*` Prometheus jobs.
  # Modules:
  #   http_2xx         — HTTP probe; accepts 200/301/302; insecure TLS OK
  #                      (cf-tunnel origins use snakeoil certs)
  #   http_2xx_strict  — HTTP probe; accepts only 200 (kept for future use)
  #   icmp             — raw-socket ping (requires NET_RAW on container)
  #   tcp_connect      — TCP handshake only
  #   ssl_expiry       — TCP+TLS handshake; emits probe_ssl_earliest_cert_expiry
  #   ssl_expiry_auth_cf — same, with SNI auth.cf.lcamaral.com (probed against the rproxy IPs)
  #   dns_lcamaral     — DNS A query for vault.d.lcamaral.com (resolver health)
  # ──────────────────────────────────────────────
  blackbox_config = <<-EOT
    modules:
      http_2xx:
        prober: http
        timeout: 5s
        http:
          preferred_ip_protocol: ip4
          valid_status_codes: [200, 301, 302]
          tls_config:
            insecure_skip_verify: true
      http_2xx_strict:
        prober: http
        timeout: 5s
        http:
          preferred_ip_protocol: ip4
          valid_status_codes: [200]
      # 2026-05-27: probes for all nginx-rproxy upstreams. Treats
      # "service responding, may need auth" as healthy (200, 30x, 401,
      # 403) and "upstream broken" as failure (502/503/504/timeout).
      # This is what would have caught the calibre 502 from the
      # ds-1 shim IP collision in under 60 s.
      http_rproxy_alive:
        prober: http
        timeout: 10s
        http:
          preferred_ip_protocol: ip4
          valid_status_codes: [200, 201, 204, 301, 302, 303, 307, 308, 401, 403]
          tls_config:
            insecure_skip_verify: true
          fail_if_ssl: false
          fail_if_not_ssl: true
      # Registry-mirror vhosts (hub.d -> zot): "/" is a 404 and "/v2/" is a
      # static Nginx 200, so neither proves the upstream answers. Probe a
      # repo that never exists: only zot's registry API returns 404 with a
      # NAME_UNKNOWN body (tags/list never triggers an upstream sync). zot
      # down => Nginx 502 HTML => no body match => probe fails.
      http_registry_api:
        prober: http
        timeout: 10s
        http:
          preferred_ip_protocol: ip4
          valid_status_codes: [404]
          fail_if_body_not_matches_regexp: ['"code":"NAME_UNKNOWN"']
          tls_config:
            insecure_skip_verify: true
          fail_if_ssl: false
          fail_if_not_ssl: true
      icmp:
        prober: icmp
        timeout: 5s
        icmp:
          preferred_ip_protocol: ip4
      tcp_connect:
        prober: tcp
        timeout: 5s
      ssl_expiry:
        prober: tcp
        timeout: 10s
        tcp:
          tls: true
          tls_config:
            insecure_skip_verify: true
      # Same probe, but it sends the SNI of the cf certificate: used against the rproxy IPs
      # (blackbox-ssl targets 192.168.59.28/.48/.49 with __param_module) to watch the cert
      # that zot sees when it reaches Keycloak at auth.cf.lcamaral.com over the LAN.
      ssl_expiry_auth_cf:
        prober: tcp
        timeout: 10s
        tcp:
          tls: true
          tls_config:
            insecure_skip_verify: true
            server_name: auth.cf.lcamaral.com
      dns_lcamaral:
        prober: dns
        timeout: 5s
        dns:
          query_name: vault.d.lcamaral.com
          query_type: A
          preferred_ip_protocol: ip4
  EOT

  # ──────────────────────────────────────────────
  # OTel Collector — OTLP/HTTP receiver → prometheus exporter
  #
  # Caching layer for the ESP32 wifi probes (otel-collector stack). The
  # probes PUSH OTLP/HTTP on :4318; the prometheus exporter holds each
  # series for 30m (metric_expiration) and serves them on :8889 for both
  # Prometheus replicas to scrape — bridging the band-switch dark windows.
  # resource_to_telemetry_conversion turns OTLP resource attributes
  # (room/instance) into Prometheus labels; enable_open_metrics keeps the
  # exposition format consistent. Collector self-telemetry on :8888.
  # ──────────────────────────────────────────────
  otelcol_config = <<-EOT
    receivers:
      otlp:
        protocols:
          http:
            endpoint: 0.0.0.0:4318
    processors:
      batch: {}
    exporters:
      prometheus:
        endpoint: 0.0.0.0:8889
        metric_expiration: 30m
        resource_to_telemetry_conversion:
          enabled: true
        enable_open_metrics: true
    service:
      telemetry:
        metrics:
          address: 0.0.0.0:8888
      pipelines:
        metrics:
          receivers: [otlp]
          processors: [batch]
          exporters: [prometheus]
  EOT

  # ──────────────────────────────────────────────
  # blackbox file_sd target lists — Phase 3h
  #
  # Each local renders the JSON body Prometheus reads via file_sd_configs.
  # Mounted into prometheus-1 and prometheus-2 at
  # /etc/prometheus/blackbox-targets/<name>.json via docker `configs:`
  # (see prometheus.yml.tftpl + prometheus-2.yml.tftpl). Editing these
  # locals re-renders the stack template, terraform sees the diff,
  # Portainer redeploys — no host filesystem coupling.
  #
  # JSON shape: a single-element array of {targets: [...]}. When more
  # structure is needed (per-target labels, env grouping), split into
  # multiple objects in the same file.
  # ──────────────────────────────────────────────
  # ──────────────────────────────────────────────
  # nginx-rproxy upstream probes — derived from vhost.d/ via fileset().
  # Adding a new vhost.d/<host>.conf auto-creates a probe on next
  # terraform apply. Filters out *.cf.lcamaral.com because those
  # resolve to Cloudflare-edge IPs from inside servers-net and
  # SNI-reject probes from this vantage (per 2026-05-27 anomaly
  # scan). External-reachability for those endpoints belongs to a
  # 3rd-party uptime monitor.
  # ──────────────────────────────────────────────
  rproxy_probe_hosts = [
    for f in fileset("${path.module}/../../dockermaster/docker/compose/nginx-rproxy/vhost.d", "*.conf") :
    trimsuffix(f, ".conf")
    if !can(regex("\\.cf\\.lcamaral\\.com$", trimsuffix(f, ".conf")))
  ]

  # Per-vhost probe overrides for hosts whose "/" is not a meaningful health
  # check. The per-target __param_module label overrides the job's default
  # module (http_rproxy_alive), so these stay in job="blackbox-rproxy" and
  # are covered by the same RProxyEndpointDown/Slow alerts.
  rproxy_probe_overrides = {
    "hub.d.lcamaral.com" = {
      path   = "/v2/library/zz-blackbox-canary/tags/list"
      module = "http_registry_api"
    }
  }
  blackbox_rproxy_targets = jsonencode(concat(
    [{
      targets = [
        for h in local.rproxy_probe_hosts : "https://${h}"
        if !contains(keys(local.rproxy_probe_overrides), h)
      ]
    }],
    [
      for h, o in local.rproxy_probe_overrides : {
        targets = ["https://${h}${o.path}"]
        labels  = { __param_module = o.module }
      } if contains(local.rproxy_probe_hosts, h)
    ]
  ))

  blackbox_http_targets = jsonencode([
    {
      targets = [
        "https://vault.d.lcamaral.com",
        "https://keycloak.d.lcamaral.com",
        "https://prometheus.d.lcamaral.com",
        "https://portainer.d.lcamaral.com",
        # Removed 2026-05-27 after Thanos 12h anomaly scan showed they
        # failed 100% of the window:
        #   - s3.d.lcamaral.com returns 403 (probe expects 2xx);
        #     MinIO console at the URL works but anonymous access is
        #     denied. Re-add with auth or probe an unauthenticated
        #     endpoint if needed.
        #   - registry.cf / login.cf / auth.cf all fast-fail TLS from
        #     inside docker-servers-net because they resolve to
        #     Cloudflare-edge IPs that SNI-reject internal probers.
        #     External-reachability validation belongs to a 3rd-party
        #     uptime monitor (see Phase 3.5 in
        #     docs/network/monitoring-plan-2026-05-26.md).
      ]
    }
  ])

  blackbox_icmp_targets = jsonencode([
    {
      targets = [
        "192.168.4.1",   # pfSense LAN gateway
        "192.168.7.11",  # NAS home-net
        "192.168.48.44", # dockermaster
        "192.168.48.45", # ds-1
        "192.168.48.46", # ds-2
        "192.168.4.236", # pihole-3 (NAS)
        "192.168.16.2",  # secondary gateway
      ]
    }
  ])

  blackbox_ssl_targets = jsonencode([
    {
      targets = [
        "vault.d.lcamaral.com:443",
        "keycloak.d.lcamaral.com:443",
        "ha.home.lcamaral.com:443",
        # Removed 2026-05-27: the three *.cf.lcamaral.com SSL probes
        # fast-fail TLS handshake from inside servers-net because
        # they resolve to Cloudflare-edge IPs that SNI-reject this
        # vantage. Cert-expiry for those endpoints is covered by
        # the wildcard *.d.lcamaral.com cert probed via
        # vault.d / keycloak.d above (same ACME issuer).
      ]
    },
    # The cf.lcamaral.com certificate (SAN auth.cf.lcamaral.com, ...) that the three
    # rproxies present for the *.cf names. zot reaches Keycloak at auth.cf.lcamaral.com over
    # the LAN (extra_hosts -> these IPs) and panics at startup if that handshake fails, so
    # each replica's cert is probed directly by IP with the auth.cf SNI. The CertExpiringSoon /
    # CertExpired / CertProbeFailed rules cover these targets like any other blackbox-ssl one.
    {
      targets = ["192.168.59.28:443", "192.168.59.48:443", "192.168.59.49:443"]
      labels  = { __param_module = "ssl_expiry_auth_cf", sni = "auth.cf.lcamaral.com" }
    }
  ])

  blackbox_dns_targets = jsonencode([
    {
      targets = [
        "192.168.100.254:53", # pihole-1 (LXC 10000)
        "192.168.59.50:53",   # pihole-2 (ds-1 macvlan)
        "192.168.4.236:53",   # pihole-3 (NAS)
        "192.168.4.1:53",     # pfSense Unbound
      ]
    }
  ])

  # Phase 3f — TCP-handshake probes for services with no native metrics.
  # FreeSWITCH: native ESL exporter deferred (znerol/freeswitch_exporter
  # is finicky); blackbox TCP on SIP 5060 is the pragmatic fallback.
  # RustDesk hbbs/hbbr: no native metrics; tcp_connect against the well-
  # known control + relay ports tells us the daemon is at least bound.
  blackbox_tcp_targets = jsonencode([
    {
      targets = [
        # RustDesk hbbs (NAT type test, ID server, TCP hole-punching)
        "hbbs.d.lcamaral.com:21115",
        "hbbs.d.lcamaral.com:21116",
        "hbbs.d.lcamaral.com:21118",
        # RustDesk hbbr (relay)
        "hbbr.d.lcamaral.com:21117",
        "hbbr.d.lcamaral.com:21119",
        # Removed 2026-05-27: freeswitch.d.lcamaral.com:5060 — SIP
        # signalling port is firewalled off the server-net VLAN
        # (intentional; only specific phones/PBX peers allowed).
        # Probe was failing 100% of the window. ESL exporter (Phase
        # 3f) will give us real FreeSWITCH-level health when it
        # lands.
      ]
    }
  ])

  # ──────────────────────────────────────────────
  # Phase 5 (initial slice): cert-expiry alert rules
  # ──────────────────────────────────────────────
  # Rendered into both prometheus replicas at
  # /etc/prometheus/rules/cert-expiry.yml. The TLS scrape targets in
  # `blackbox_ssl_targets` already feed `probe_ssl_earliest_cert_expiry`
  # — these rules turn that into actionable alerts. Two thresholds:
  #   - Warning at 14 days remaining (leaves time for a calm renewal)
  #   - Critical at 3 days OR already expired
  # The 2026-04-29 incident (ha.home.lcamaral.com cert expired Mar 16
  # and went unnoticed for 6 weeks) is exactly what these would catch.
  # All `$` chars in Prometheus alert templates are doubled to `$$` so
  # they survive Terraform's templatefile() interpolation and reach
  # Prometheus's own Go template engine intact (which then resolves
  # `$labels` and `$value` at alert-firing time).
  prometheus_rules_yml = <<-EOT
    groups:
      - name: tls-certificates
        interval: 5m
        rules:
          - alert: CertExpiringSoon
            expr: (probe_ssl_earliest_cert_expiry - time()) / 86400 < 14 and (probe_ssl_earliest_cert_expiry - time()) > 0
            for: 1h
            labels:
              severity: warning
              category: tls
            annotations:
              summary: "TLS cert for {{ $$labels.instance }} expires in less than 14 days"
              description: |
                Certificate served by {{ $$labels.instance }} expires in
                {{ printf "%.1f" $$value }} days. Check pfSense ACME renewal
                status and that the renewed cert propagated to nginx-rproxy.
                Source-of-truth on pfSense: /conf/acme/<domain>.crt; deployed
                copy: /nfs/dockermaster/docker/nginx-rproxy/config/cert/.
          - alert: CertExpired
            expr: (probe_ssl_earliest_cert_expiry - time()) <= 0
            for: 5m
            labels:
              severity: critical
              category: tls
            annotations:
              summary: "TLS cert for {{ $$labels.instance }} HAS EXPIRED"
              description: |
                Certificate served by {{ $$labels.instance }} has expired.
                Browsers will refuse to load this URL. Pull the fresh cert
                from pfSense (/conf/acme/<domain>.crt) to dockermaster
                (/nfs/dockermaster/docker/nginx-rproxy/config/cert/) and
                reload nginx-rproxy immediately.
          - alert: CertProbeFailed
            expr: probe_success{job="blackbox-ssl"} == 0
            for: 15m
            labels:
              severity: warning
              category: tls
            annotations:
              summary: "TLS probe to {{ $$labels.instance }} failing"
              description: |
                blackbox_exporter cannot establish a TLS handshake to
                {{ $$labels.instance }} for the past 15 minutes. Either the
                target is down or the listening cert/cipher set is broken.

      # 2026-05-27: alerts on nginx-rproxy upstream health. The
      # http_rproxy_alive module marks 5xx/timeout as failures,
      # treats 2xx/30x/401/403 as healthy. Probe fires every 30s,
      # alert at 2m gives 4 consecutive failed scrapes — enough to
      # filter momentary blips without missing real outages.
      - name: rproxy-endpoints
        interval: 1m
        rules:
          - alert: RProxyEndpointDown
            expr: probe_success{job="blackbox-rproxy"} == 0
            for: 2m
            labels:
              severity: warning
              category: rproxy
            annotations:
              summary: "rproxy upstream {{ $$labels.instance }} not responding"
              description: |
                blackbox-exporter probe to {{ $$labels.instance }} has been
                failing for at least 2 minutes (5xx, timeout, or TLS error).
                The reverse-proxy vhost exists but its upstream is unreachable.
                Common causes: macvlan IP collision with a shim, container
                exited, upstream port wrong, cert mismatch. Check the rproxy
                vhost file under
                dockermaster/docker/compose/nginx-rproxy/vhost.d/
                and compare its `proxy_pass` upstream to the actual
                container `docker inspect` IP/port.
          - alert: RProxyEndpointSlow
            expr: probe_duration_seconds{job="blackbox-rproxy"} > 5
            for: 5m
            labels:
              severity: info
              category: rproxy
            annotations:
              summary: "rproxy upstream {{ $$labels.instance }} slow (>5s)"
              description: |
                Probe to {{ $$labels.instance }} has been taking over 5s for
                5 minutes. Upstream is responding but slowly — could be DB
                load, NFS contention, or downstream service degradation.

      # 2026-11-12: zot error visibility. On 2026-11-11 22:41 MST an NFS stall left zot's
      # meta.db returning EIO: the OIDC callback answered 500 and nothing alerted, because pulls
      # and the blackbox probe of zot.d kept working. zot exports
      # zot_http_requests_total{code}; a 5xx series only appears after the first error, so the
      # rule compares the sum with its value 15m ago (`or vector(0)` covers the new series).
      # It stays firing for ~15m after an error, which is also what email/Telegram dedup wants.
      - name: zot
        interval: 1m
        rules:
          - alert: ZotServerErrors
            expr: sum(zot_http_requests_total{job="zot",code=~"5.."}) - (sum(zot_http_requests_total{job="zot",code=~"5.."} offset 15m) or vector(0)) > 0
            labels:
              severity: warning
              category: registry
            annotations:
              summary: "zot answered HTTP 5xx in the last 15 minutes"
              description: |
                zot returned a 5xx. On the registry this is mostly a storage or
                metadata error (e.g. `input/output error` on meta.db after an NFS
                stall, or a failed on-demand sync). Check
                `docker logs zot | grep '"level":"error"'` on dockermaster. Since
                the metadata DB moved to the local `zot-meta` volume, an EIO there
                means a local-disk problem. `docker restart zot` clears a wedged DB handle.
          - alert: ZotGCErrors
            expr: sum(zot_gc_runs_total{job="zot",error="true"}) - (sum(zot_gc_runs_total{job="zot",error="true"} offset 1h) or vector(0)) > 0
            labels:
              severity: warning
              category: registry
            annotations:
              summary: "zot garbage collection failed in the last hour"
              description: |
                A zot GC run finished with error="true". Check the zot log
                (`docker logs zot | grep -i gc`) for the store it failed on.
          - alert: ZotMetricsDown
            expr: up{job="zot"} == 0
            for: 5m
            labels:
              severity: warning
              category: registry
            annotations:
              summary: "Prometheus cannot scrape zot (/metrics) for 5 minutes"
              description: |
                zot's /metrics endpoint is not answering. If the blackbox probe of
                https://zot.d.lcamaral.com is also failing, zot is down; if not, only
                the metrics listener or the macvlan path (192.168.59.5:5000) is broken.
          - alert: ZotMetaBackupStale
            expr: time() - zot_meta_backup_last_success_timestamp_seconds{job="zot-meta-backup"} > 129600
            for: 30m
            labels:
              severity: warning
              category: registry
            annotations:
              summary: "zot meta.db has no successful backup for more than 36 hours"
              description: |
                The zot-meta-backup sidecar (dockermaster) copies meta.db to
                /nfs/dockermaster/docker/zot/backup every night and keeps 7 days. Check
                `docker logs zot-meta-backup` (a busy zot can reject copies for a few attempts; it
                logs ERROR when a whole run fails) and that the NAS mount is writable. A value of 0
                means no backup has succeeded since the sidecar was created.
          - alert: ZotMetaBackupDown
            expr: up{job="zot-meta-backup"} == 0
            for: 15m
            labels:
              severity: warning
              category: registry
            annotations:
              summary: "Prometheus cannot scrape the zot-meta-backup sidecar for 15 minutes"
              description: |
                The sidecar shares zot's network namespace, so this also fires when zot is
                recreated and the sidecar did not follow. `docker ps` on dockermaster should show
                zot-meta-backup healthy; redeploy the zot stack if it is not.

      # 2026-06-10: ESP32-C5 wifi-probe fleet health. Motivated by the
      # internet_https outage (05:53-08:33) that no rule caught: failures
      # rendered as near-zero latency on dashboards and status-code froze
      # at 204. blackbox-exporter also emits probe_success, so every rule
      # here MUST filter job="wifi-probe".
      # 2026-11-08: the collector serves a dead probe's LAST push for 30m, so
      # state alerts (InternetDown / ProbeFailing / HeapLow) are gated on
      # the probe still pushing (uptime advanced within 10m). A dead probe
      # then raises only WifiProbeNoData, not stale-value noise.
      - name: wifi-probes
        interval: 1m
        rules:
          - alert: OtelCollectorDown
            expr: up{job="otel-collector"} == 0
            for: 5m
            labels:
              severity: critical
              category: wifi-probe
            annotations:
              summary: "otel-collector down — wifi-probe push pipeline blind"
              description: |
                Prometheus cannot scrape the OTLP collector
                (192.168.59.46:8888) for 5m. ALL rooms stop reporting (probes
                push to it; Prometheus scrapes its :8889 cache). Check the
                otel-collector Portainer stack on dockermaster.
          - alert: WifiProbeNoData
            # Every probe seen in 24h whose uptime hasn't advanced in 10m. The
            # old `changes(...[10m]) == 0` needs the series to exist, so it
            # silently RESOLVED ~10m after the collector expired a dead probe
            # (30m) — garage 2026-11-08: firing 12:11, resolved 12:30, still
            # dead until 12:40. Retiring/renaming a probe => silence for 24h.
            expr: >-
              max by (room, instance) (last_over_time(wifi_probe_uptime_seconds{job="wifi-probe"}[24h]))
              unless on (instance) changes(wifi_probe_uptime_seconds{job="wifi-probe"}[10m]) > 0
            for: 10m
            labels:
              severity: critical
              category: wifi-probe
            annotations:
              summary: "wifi-probe {{ $$labels.room }} stopped pushing"
              description: |
                No fresh OTLP push from {{ $$labels.instance }}
                ({{ $$labels.room }}) for 10m — uptime stopped advancing. Keeps
                firing after the collector expires the series (30m), for up to
                24h of silence. Device crashed, lost WiFi, can't reach the
                collector :4318, or its push is wedged. Try
                http://{{ $$labels.instance }}/status then POST /reboot (token).
          - alert: WifiProbeInternetDown
            expr: >-
              max by (room) (probe_success{job="wifi-probe", probe="internet_https"}
              and on (instance) changes(wifi_probe_uptime_seconds{job="wifi-probe"}[10m]) > 0) == 0
            for: 10m
            labels:
              severity: critical
              category: wifi-probe
            annotations:
              summary: "internet_https failing on ALL bands in {{ $$labels.room }}"
              description: |
                The HTTPS canary (google generate_204) is failing on every
                band of the {{ $$labels.room }} probe for 10m. If
                internet_ip/lan_dns are still green this is a TLS/path
                issue, not WiFi. Check probe_last_error_stage to see the
                failing stage (1=dns 2=tcp 3=tls 4=http 5=timeout).
          - alert: WifiProbeProbeFailing
            expr: >-
              probe_success{job="wifi-probe"} == 0
              and on (instance) changes(wifi_probe_uptime_seconds{job="wifi-probe"}[10m]) > 0
            for: 20m
            labels:
              severity: warning
              category: wifi-probe
            annotations:
              summary: "{{ $$labels.probe }} failing on {{ $$labels.room }}/{{ $$labels.band }}"
              description: |
                Probe {{ $$labels.probe }} ({{ $$labels.target }}) on
                {{ $$labels.room }} band {{ $$labels.band }} has failed
                every round for 20m. Single band/probe — likely local
                (AP band health, DNS, or target-specific).
          - alert: WifiProbeStale
            expr: probe_last_success_age_seconds{job="wifi-probe"} > 1800
            for: 5m
            labels:
              severity: warning
              category: wifi-probe
            annotations:
              summary: "{{ $$labels.probe }} on {{ $$labels.room }}/{{ $$labels.band }} stale {{ printf \"%.0f\" $$value }}s"
              description: |
                No successful {{ $$labels.probe }} probe on
                {{ $$labels.room }}/{{ $$labels.band }} for 30m. Catches a
                frozen probe engine or a band that never reconnects even
                when probe_success still reads 1 from a stale gauge.
          - alert: WifiProbeFrequentReboots
            # fw >= 0.12.0: NVS boot counter (survives power loss, unaffected by
            # the collector cache). 0.11.1 rebooted ~1.5x per 6 h from the heap
            # watchdog; 3+ in 6 h means a reboot loop or a regression.
            expr: >-
              (max by (room) (wifi_probe_boot_count{job="wifi-probe"})
              - max by (room) (wifi_probe_boot_count{job="wifi-probe"} offset 6h)) >= 3
            for: 5m
            labels:
              severity: warning
              category: wifi-probe
            annotations:
              summary: "wifi-probe {{ $$labels.room }} rebooted {{ $$value }} times in 6 h"
              description: |
                The {{ $$labels.room }} probe booted {{ $$value }} times in the
                last 6 h. Check the cause of the current boot
                (wifi_probe_boot_info restart_cause: heap_wd = fragmentation,
                stall/no_link = liveness supervisor, unplanned = crash or
                power) on the WiFi Probes dashboard (Device Health).
          - alert: WifiProbeHeapLow
            expr: >-
              wifi_probe_heap_largest_free_block_bytes{job="wifi-probe"} < 32768
              and on (instance) changes(wifi_probe_uptime_seconds{job="wifi-probe"}[10m]) > 0
            for: 15m
            labels:
              severity: critical
              category: wifi-probe
            annotations:
              summary: "wifi-probe {{ $$labels.room }} heap fragmenting ({{ $$value }} B largest block)"
              description: |
                Largest contiguous free block under 32 KiB for 15m. OTA
                needs ~16 KiB contiguous for TLS — below that the device
                can only be recovered via /reboot or power-cycle. This is
                the phase-12 fragmentation regression guard.

      # 2026-12-05: Keycloak DB pair (repmgr). Before this group only a 6h lag rule existed
      # (thanos-rules.yml), so a dead node, a lost standby or two primaries went unseen.
      # Runbook: dockermaster/docker/postgres-repmgr/README.md. A planned switchover takes
      # about 30-40 s, so the `for` windows stay above that.
      - name: keycloak-db
        interval: 30s
        rules:
          - alert: KeycloakDBNodeDown
            expr: (pg_up{job="postgres",instance=~"keycloak-db-.*"} == 0) or (up{job="postgres",instance=~"keycloak-db-.*"} == 0)
            for: 3m
            labels:
              severity: warning
              category: keycloak-db
            annotations:
              summary: "{{ $$labels.instance }} is down or not scrapeable"
              description: |
                postgres_exporter for {{ $$labels.instance }} cannot reach the
                database (pg_up=0), or Prometheus cannot reach the exporter.
                SSO still works while the other node is primary, but there is
                no HA. Check `docker logs` of the node and the README runbook.
          - alert: KeycloakDBPrimaryCountWrong
            expr: (count(pg_replication_is_replica{job="postgres",instance=~"keycloak-db-.*"} == 0 and on(instance) pg_up{job="postgres"} == 1) or vector(0)) != 1
            for: 2m
            labels:
              severity: critical
              category: keycloak-db
            annotations:
              summary: "Keycloak DB has {{ $$value }} primaries (expected 1)"
              description: |
                0 primaries: Keycloak cannot write and SSO logins fail.
                2 primaries: split brain, the nodes accept different writes.
                Run `repmgr cluster show` in a node (README runbook) before
                any change.
          - alert: KeycloakDBStandbyNotStreaming
            expr: (count(pg_stat_replication_pg_wal_lsn_diff{job="postgres",instance=~"keycloak-db-.*"}) or vector(0)) < 1
            for: 5m
            labels:
              severity: warning
              category: keycloak-db
            annotations:
              summary: "Keycloak DB primary has no streaming standby"
              description: |
                pg_stat_replication on the primary is empty for 5m. A failure
                of the primary now would stop SSO. Check the standby node.

      # 2026-06-27: pihole-exporter (amonacoos/pihole6_exporter) leaks one
      # socket FD per failed scrape and never exits. exporter-1 spin-looped
      # a full core for ~10d after reaching the 1024 nofile ceiling, and
      # nothing caught it: restart:unless-stopped never fires (the process
      # spins, it doesn't crash), the distroless image has no healthcheck,
      # and up==0 never tripped because it kept serving stale scrapes.
      # CpuRunaway is the detector that would have fired — it watches
      # cAdvisor CPU, not liveness. Stacks now cap cpus=0.5 so a wedge sits
      # at the cap; this rule still catches it before the nightly Rundeck
      # reset runs.
      - name: pihole-exporters
        interval: 1m
        rules:
          - alert: PiholeExporterCpuRunaway
            expr: rate(container_cpu_usage_seconds_total{name=~"pihole-exporter-.*"}[5m]) > 0.4
            for: 15m
            labels:
              severity: warning
              category: pihole
            annotations:
              summary: "pihole-exporter {{ $$labels.name }} burning CPU ({{ printf \"%.2f\" $$value }} cores)"
              description: |
                {{ $$labels.name }} has sustained >0.4 cores for 15m. This
                exporter leaks a socket FD on every failed scrape; a hot spin
                means it is approaching (or capped at) its nofile ceiling and
                can no longer open new connections. Restart resets its FD
                table (docker restart {{ $$labels.name }}); the nightly
                pihole-exporter-restart Rundeck job does this automatically.
                Root trigger is usually a flapping path to the scrape target.
          - alert: PiholeExporterDown
            expr: up{job="pihole"} == 0
            for: 10m
            labels:
              severity: warning
              category: pihole
            annotations:
              summary: "pihole-exporter for {{ $$labels.instance }} not scrapeable"
              description: |
                Prometheus cannot scrape the pihole-exporter for
                {{ $$labels.instance }} for 10m. When the exporter exhausts
                its FDs it can no longer accept the scrape connection, so this
                fires alongside PiholeExporterCpuRunaway in a full wedge. Also
                fires if the container is stopped or the Pi-hole itself is
                unreachable. Check the matching pihole-exporter-N Portainer
                stack and the path to the Pi-hole.

      # 2026-06-30: pfSense ix0 10G SFP+ LAN-trunk optic health. A marginal
      # optic on the ix0 <-> switch24a Te1/0/27 run corrupts the pfSense-TX
      # strand; when every LAN host behind the switch goes unreachable the
      # ix0-watchdog bounces the trunk (down/up), blipping EVERY LAN VLAN +
      # internet for ~30-50s. These fire off the node_exporter textfile
      # metrics from /usr/local/bin/ix0_link_metrics.sh (instance="pfsense").
      # Runbook: docs/network/2026-06-28-ix0-optic-flap-handoff.md
      - name: pfsense-network
        interval: 1m
        rules:
          - alert: Ix0LinkFlapping
            expr: increase(pfsense_link_flaps_total{device="ix0"}[15m]) > 0
            for: 0m
            labels:
              severity: warning
              category: network
            annotations:
              summary: "pfSense ix0 LAN trunk flapped ({{ printf \"%.0f\" $$value }}x in 15m)"
              description: |
                The ix0 10G SFP+ trunk to switch24a Te1/0/27 bounced
                {{ printf "%.0f" $$value }} time(s) in the last 15m — every LAN
                VLAN + internet blipped ~30-50s per flap. Root cause is a
                marginal optic/fiber on the ix0<->Te1/0/27 run (pfSense-TX ->
                switch-RX strand). Clean+reseat both LC endfaces, then swap the
                pfSense ix0 optic (most-likely part). Hardware runbook:
                docs/network/2026-06-28-ix0-optic-flap-handoff.md
          - alert: Ix0FlapStorm
            expr: increase(pfsense_link_flaps_total{device="ix0"}[1h]) >= 3
            for: 0m
            labels:
              severity: critical
              category: network
            annotations:
              summary: "pfSense ix0 LAN trunk flap storm ({{ printf \"%.0f\" $$value }}x in 1h)"
              description: |
                ix0 bounced {{ printf "%.0f" $$value }} times in the last hour
                — the optic is actively failing and the watchdog is fighting it.
                Expect repeated whole-LAN + internet outages until the hardware
                is swapped. Escalate now: read DDM at the rack (Omada
                http://192.168.32.55:8088 -> switch24a -> Port 27) and walk the
                hardware action list in
                docs/network/2026-06-28-ix0-optic-flap-handoff.md.
          - alert: Ix0LinkDown
            expr: pfsense_link_up{device="ix0"} == 0
            for: 1m
            labels:
              severity: critical
              category: network
            annotations:
              summary: "pfSense ix0 LAN trunk DOWN"
              description: |
                ix0 (10G LAN trunk to switch24a Te1/0/27) has reported link
                down for 1m. Either the ix0-watchdog already bounced it
                (recovers in ~30-50s) or it cannot — while down, ALL LAN VLANs
                (HOME/IoT/SVR/GUEST) + internet are offline. Check the optic and
                STP state on switch24a Port 27.

          # ---- 2026-08-17: optic degradation early-warning + auto-bounce
          # outcome. Added after this failure mode ran undetected through three
          # incidents (2026-08-05, -08-13, -08-16). remote_faults is the switch
          # telling us it cannot cleanly receive our TX; it is the EARLIEST
          # signal we get and it climbs for days before humans notice slowness.
          # Thresholds from measured history: healthy-after-bounce 0.03/s,
          # degrading 3-13/s, fully faulted 60/s. NOTE the rate is NOT
          # proportional to loss (60/s gave 3-6%; 13.3/s gave 24%) — treat it as
          # "the optic is drifting", and use the loss alerts below for impact.
          - alert: Ix0OpticDegrading
            expr: rate(pfsense_ix0_remote_faults_total{device="ix0"}[15m]) > 0.5
            for: 15m
            labels:
              severity: warning
              category: network
            annotations:
              summary: "pfSense ix0 optic degrading ({{ printf \"%.1f\" $$value }} remote faults/s)"
              description: |
                switch24a Te1/0/27 is signalling Remote Fault at
                {{ printf "%.1f" $$value }}/s — it cannot cleanly receive
                pfSense's TX on the ix0 10Gbase-SR run. This climbs for DAYS
                before bulk TCP visibly collapses, so act now rather than
                waiting for "the internet is slow".
                Confirm the direction is still TX-only (local_faults and
                crc_errs should stay flat):
                  ssh pfsense 'sysctl dev.ix.0.mac_stats | grep faults'
                The real fix is hardware — replace the pfSense-side OEM optic:
                docs/network/2026-06-28-ix0-optic-flap-handoff.md
          - alert: Ix0OpticFaultStorm
            expr: rate(pfsense_ix0_remote_faults_total{device="ix0"}[5m]) > 10
            for: 5m
            labels:
              severity: critical
              category: network
            annotations:
              summary: "pfSense ix0 optic faulting hard ({{ printf \"%.1f\" $$value }}/s)"
              description: |
                Remote Fault rate {{ printf "%.1f" $$value }}/s on ix0. At this
                level large-frame loss has historically been 10-25%, which
                collapses every LAN client's throughput to single-digit Mbps
                (Mathis: ~1.22*MSS/(RTT*sqrt(loss))) while the router's own WAN
                path stays fast — so it will NOT look like an outage.
                Replace the optic: docs/network/2026-06-28-ix0-optic-flap-handoff.md

          # ---- Measured impact. This is what actually decides the auto-bounce,
          # and it MUST be measured with large frames: loss here is bit-error
          # driven, so 56 B probes read ~0% while 1400 B reads 20%.
          - alert: Ix0LargeFrameLoss
            expr: pfsense_ix0_large_frame_loss_percent{device="ix0"} >= 5
            for: 5m
            labels:
              severity: warning
              category: network
            annotations:
              summary: "pfSense ix0 dropping {{ printf \"%.0f\" $$value }}% of large frames to {{ $$labels.target }}"
              description: |
                {{ printf "%.0f" $$value }}% loss at 1400B toward
                {{ $$labels.target }} across the ix0 trunk. Small-packet probes
                (ping, dpinger, DNS) may still look perfectly clean — this only
                bites bulk TCP until it gets much worse.
          - alert: Ix0LargeFrameLossCritical
            expr: pfsense_ix0_large_frame_loss_percent{device="ix0"} >= 15
            for: 5m
            labels:
              severity: critical
              category: network
            annotations:
              summary: "pfSense ix0 dropping {{ printf \"%.0f\" $$value }}% of large frames to {{ $$labels.target }}"
              description: |
                Severe large-frame loss ({{ printf "%.0f" $$value }}%) toward
                {{ $$labels.target }}. Every LAN client is effectively at a few
                Mbps. Small packets are now affected too at this level, so DNS,
                dpinger, Prometheus scrapes and NFS heartbeats are exposed —
                expect second-order failures that do not look network-related.

          # ---- Auto-bounce outcome. The watchdog verifies its own work: after
          # a degraded-triggered bounce it settles 180s and re-measures. A FAILED
          # bounce is the signal that deferring the hardware swap has stopped
          # being viable — bouncing used to restore 0.0% loss (2026-08-13) and
          # by 2026-08-17 only reached 8.3%.
          - alert: Ix0AutoBounceFailed
            expr: pfsense_ix0_watchdog_last_bounce_succeeded{device="ix0"} == 0
            for: 0m
            labels:
              severity: critical
              category: network
            annotations:
              summary: "pfSense ix0 auto-bounce did NOT restore the link"
              description: |
                ix0-watchdog bounced the trunk (costing a ~30-50s whole-LAN
                outage) and large-frame loss did NOT drop below the success
                threshold afterwards. The retrain workaround is wearing out.
                Schedule the optic replacement now — every further bounce is an
                outage that buys nothing:
                docs/network/2026-06-28-ix0-optic-flap-handoff.md
          - alert: Ix0WatchdogDisarmed
            expr: pfsense_ix0_watchdog_disarmed{device="ix0"} == 1
            for: 0m
            labels:
              severity: critical
              category: network
            annotations:
              summary: "pfSense ix0 auto-bounce has DISARMED itself"
              description: |
                ix0-watchdog hit its consecutive-failure limit and disabled
                auto-bouncing, because bouncing no longer restores the link.
                The LAN will now stay degraded until the hardware is fixed —
                nothing is going to rescue it automatically.
                Replace the pfSense-side optic (SN CS101O32050), then re-arm:
                  ssh pfsense '/usr/local/sbin/ix0-watchdog.sh reset'
                Runbook: docs/network/2026-06-28-ix0-optic-flap-handoff.md
          - alert: Ix0AutoBounceOccurred
            expr: increase(pfsense_ix0_watchdog_bounces_total{device="ix0",reason="degraded"}[15m]) > 0
            for: 0m
            labels:
              severity: warning
              category: network
            annotations:
              summary: "pfSense ix0 auto-bounced due to large-frame loss"
              description: |
                ix0-watchdog detected sustained large-frame loss and bounced the
                trunk, blipping every LAN VLAN + internet for ~30-50s. This is
                the automation working as designed — but it is a workaround for
                a failing optic, not a fix.

          # ---- Staleness. The collector silently stopped updating for days at
          # a time before 2026-08-17 (a falsy last command suppressed the atomic
          # `mv`), which would have made every alert above quietly useless. Alert
          # on the heartbeat, and on the metric vanishing entirely.
          - alert: Ix0MetricsStale
            expr: time() - pfsense_link_metrics_last_run_timestamp_seconds{device="ix0"} > 600
            for: 5m
            labels:
              severity: warning
              category: network
            annotations:
              summary: "pfSense ix0 link metrics are stale ({{ printf \"%.0f\" $$value }}s old)"
              description: |
                /usr/local/bin/ix0_link_metrics.sh has not published for over
                10 minutes, so every ix0 optic alert is flying blind. Check the
                cron entry (pfsense/cron-jobs.yml) and run it by hand.
          - alert: Ix0WatchdogNotRunning
            expr: absent(pfsense_ix0_watchdog_up{device="ix0"}) == 1 or time() - pfsense_ix0_watchdog_last_run_timestamp_seconds{device="ix0"} > 600
            for: 10m
            labels:
              severity: warning
              category: network
            annotations:
              summary: "pfSense ix0-watchdog is not reporting"
              description: |
                The ix0-watchdog daemon has stopped publishing its heartbeat, so
                nothing is watching for the degraded (large-frame-loss) failure
                mode and nothing will auto-bounce.
                  ssh pfsense '/usr/local/sbin/ix0-watchdog.sh status'
                A per-minute keepalive cron should restart it; if it does not,
                the daemon is crash-looping.

          # ---- Optic DDM. Listed as an open follow-up in the 2026-06-28
          # runbook and never built. RX power reads the switch->pfSense
          # direction (still pristine at -3.0 dBm, which is what exonerates the
          # switch); TX bias rising is the classic dying-laser signature.
          - alert: Ix0OpticRxPowerLow
            expr: pfsense_sfp_rx_power_dbm{device="ix0"} < -12
            for: 10m
            labels:
              severity: warning
              category: network
            annotations:
              summary: "pfSense ix0 optic RX power low ({{ printf \"%.2f\" $$value }} dBm)"
              description: |
                RX power {{ printf "%.2f" $$value }} dBm on the ix0 optic
                (10G-SR healthy range -3..-10, marginal below about -12, loss of
                signal near -17). This measures the switch->pfSense direction.
                It degrading would be a NEW fault: through the 2026 optic saga
                this direction stayed clean at -3.0 dBm. Suspect a dirty or bent
                LC endface, or the switch-side transmitter.
          - alert: Ix0OpticTxBiasHigh
            expr: pfsense_sfp_tx_bias_ma{device="ix0"} > 10
            for: 10m
            labels:
              severity: warning
              category: network
            annotations:
              summary: "pfSense ix0 optic TX bias climbing ({{ printf \"%.2f\" $$value }} mA)"
              description: |
                Laser TX bias {{ printf "%.2f" $$value }} mA (baseline 6.86 mA).
                A rising bias current means the laser is being driven harder to
                hold output power — the classic signature of a dying
                transmitter, and this module's TX strand is already the
                suspected fault. Replace it:
                docs/network/2026-06-28-ix0-optic-flap-handoff.md

      # ---- switch24a (TL-SG3428X, Omada-managed). Added 2026-11-21 after the
      # 2026-11-16 outage: Te1/0/27 lost carrier, a pfSense reboot did not
      # restore it, and only a switch power cycle did. A controller-managed
      # switch sends no syslog (Omada: "Syslog Server N/A"; the NAS has had no
      # switch syslog since 2026-06-18) and Omada holds no events, so SNMP is the
      # only record. Metrics come from job snmp-switch24a (instance="switch24a").
      # NOTE: that scrape crosses ix0 (SVR -> pfSense -> ADMIN). During an ix0
      # outage these rules go quiet or fire Switch24aScrapeDown; they do not
      # record the outage itself. Evidence:
      # docs/network/evidence/2026-11-21-ix0-restore-timeline.md
      - name: switch24a
        interval: 1m
        rules:
          - alert: Switch24aScrapeDown
            expr: up{job="snmp-switch24a"} == 0
            for: 5m
            labels:
              severity: warning
              category: network
            annotations:
              summary: "switch24a SNMP scrape failing"
              description: |
                Prometheus has not read switch24a over SNMP for 5m. Either the
                switch is down or stuck, or the path is broken: the scrape
                crosses ix0 (check Ix0LinkDown and pfSense igc3/ADMIN first).
                While this fires, every other switch24a alert is blind.

          - alert: Switch24aRebooted
            expr: sysUpTime{instance="switch24a"} < 60000 or resets(sysUpTime{instance="switch24a"}[15m]) > 0
            for: 0m
            labels:
              severity: warning
              category: network
            annotations:
              summary: "switch24a restarted"
              description: |
                switch24a rebooted or was power-cycled in the last 15 minutes
                (sysUpTime below 10 minutes, or a reset seen). On 2026-11-16 a power cycle was the
                only thing that cleared a stuck Te1/0/27. Find out who did it
                and why. Every port, including the ix0 trunk, blipped.

          - alert: Switch24aTenGigPortDown
            expr: ifOperStatus{instance="switch24a",ifName=~"ten-gigabitEthernet 1/0/2[5-8]"} != 1 and on(ifIndex) ifAdminStatus{instance="switch24a"} == 1
            for: 2m
            labels:
              severity: critical
              category: network
            annotations:
              summary: "switch24a {{ $$labels.ifName }} ({{ $$labels.ifAlias }}) is down"
              description: |
                10G port {{ $$labels.ifName }} ({{ $$labels.ifAlias }}) is
                administratively up but has no link. Te1/0/27 is the pfSense ix0
                trunk (the whole LAN), 1/0/28 Proxmox, 1/0/25 and 1/0/26 other
                10G links. On 2026-11-16 Te1/0/27 stayed down through a pfSense
                reboot and recovered only after a switch power cycle.
                Evidence: docs/network/evidence/2026-11-21-ix0-restore-timeline.md

          - alert: Switch24aTenGigPortFlapped
            expr: changes(ifLastChange{instance="switch24a",ifName=~"ten-gigabitEthernet 1/0/2[5-8]"}[10m]) > 0
            for: 0m
            labels:
              severity: warning
              category: network
            annotations:
              summary: "switch24a {{ $$labels.ifName }} ({{ $$labels.ifAlias }}) changed link state"
              description: |
                ifLastChange moved on {{ $$labels.ifName }} in the last 10m, so the
                port went down and up (or the switch restarted). This catches
                flaps shorter than the 30s scrape interval. Compare with
                Ix0LinkFlapping on pfSense for the other end of Te1/0/27.

          - alert: Switch24aTenGigInputErrors
            expr: rate(ifInErrors{instance="switch24a",ifName=~"ten-gigabitEthernet 1/0/2[5-8]"}[15m]) > 0.1
            for: 15m
            labels:
              severity: warning
              category: network
            annotations:
              summary: "switch24a {{ $$labels.ifName }} input errors {{ printf \"%.2f\" $$value }}/s"
              description: |
                {{ $$labels.ifName }} ({{ $$labels.ifAlias }}) counted
                {{ printf "%.2f" $$value }} receive errors per second over 15m.
                Healthy is 0. Te1/0/27 was about 0.2/s on 2026-11-16. Te1/0/25
                (a 10G link to the AP switch) was 3.6/s on 2026-11-16 and 47/s on
                2026-11-21: that link is a separate fault nobody has traced yet.
                Counters: switch24a dashboard, panel "Te1/0/27 input errors /s".

      # 2026-11-22: HP Smart Array P420i on the Proxmox host. The collector
      # hosts/proxmox/storage-monitoring/homelab-smart-array-collect writes
      # these series through the node_exporter textfile collector every 5m.
      - name: smart-array
        interval: 1m
        rules:
          - alert: SmartArrayCapacitorFailed
            expr: homelab_smart_array_capacitor_ok == 0
            for: 15m
            labels:
              severity: warning
              category: storage
            annotations:
              summary: "{{ $$labels.instance }} {{ $$labels.model }} cache capacitor failed"
              description: |
                The cache battery or capacitor on {{ $$labels.instance }} does not
                report OK. Read the live state: ssacli ctrl slot={{ $$labels.slot }} show status.
                Replace the capacitor pack. See the node Notes block in Proxmox.
          - alert: SmartArrayWriteCacheWithoutCapacitor
            expr: |
              homelab_smart_array_capacitor_ok == 0
              and on (instance, slot) homelab_smart_array_no_battery_write_cache_enabled == 1
            for: 15m
            labels:
              severity: warning
              category: storage
            annotations:
              summary: "{{ $$labels.instance }} write cache is on without a working capacitor"
              description: |
                No-Battery Write Cache is Enabled while the capacitor has failed.
                A power cut can lose cached writes and corrupt data on the RAID
                volumes. Replace the capacitor, or turn this setting off with ssacli.
          - alert: SmartArrayControllerNotOK
            expr: homelab_smart_array_controller_ok == 0 or homelab_smart_array_cache_ok == 0
            for: 5m
            labels:
              severity: critical
              category: storage
            annotations:
              summary: "{{ $$labels.instance }} Smart Array controller or cache not OK"
              description: |
                ssacli reports the controller or cache status is not OK on
                {{ $$labels.instance }}. Run: ssacli ctrl slot={{ $$labels.slot }} show detail.
          - alert: SmartArrayLogicalDriveNotOK
            expr: homelab_smart_array_logical_drive_ok == 0
            for: 5m
            labels:
              severity: critical
              category: storage
            annotations:
              summary: "{{ $$labels.instance }} RAID {{ $$labels.raid }} volume {{ $$labels.volume }} not OK"
              description: |
                Logical drive {{ $$labels.volume }} ({{ $$labels.size }}) is degraded,
                rebuilding or failed. Run: ssacli ctrl slot={{ $$labels.slot }} ld all show detail.
          - alert: SmartArrayPhysicalDriveNotOK
            expr: homelab_smart_array_physical_drive_ok == 0
            for: 5m
            labels:
              severity: critical
              category: storage
            annotations:
              summary: "{{ $$labels.instance }} drive {{ $$labels.bay }} not OK"
              description: |
                Drive {{ $$labels.bay }} ({{ $$labels.model }}, {{ $$labels.type }},
                role {{ $$labels.role }}) does not report OK. Run:
                ssacli ctrl slot={{ $$labels.slot }} pd {{ $$labels.bay }} show detail.
          - alert: SmartArrayDriveSmartFailed
            expr: homelab_smart_array_physical_drive_smart_passed == 0
            for: 15m
            labels:
              severity: warning
              category: storage
            annotations:
              summary: "{{ $$labels.instance }} drive {{ $$labels.bay }} failed its SMART check"
              description: |
                smartctl reports a failed self-assessment for drive {{ $$labels.bay }}.
                The controller can still call it OK. Plan a replacement.
          - alert: SmartArraySSDWearHigh
            expr: homelab_smart_array_ssd_life_left_percent < 20
            for: 1h
            labels:
              severity: warning
              category: storage
            annotations:
              summary: "{{ $$labels.instance }} SSD {{ $$labels.bay }} has {{ $$value }}% life left"
              description: |
                SMART reports {{ $$value }}% remaining life for SSD {{ $$labels.bay }}.
                Budget SSDs can report this value badly. Compare with smartctl -a.
          - alert: SmartArrayDriveHot
            expr: homelab_smart_array_physical_drive_temperature_celsius > 55
            for: 15m
            labels:
              severity: warning
              category: storage
            annotations:
              summary: "{{ $$labels.instance }} drive {{ $$labels.bay }} at {{ $$value }} C"
              description: |
                Drive {{ $$labels.bay }} stayed above 55 C for 15 minutes.
                Check server fans and airflow.
          - alert: SmartArrayCollectorStale
            expr: |
              time() - homelab_smart_array_collector_last_success_timestamp_seconds > 1800
              or absent(homelab_smart_array_collector_last_success_timestamp_seconds{instance="proxmox"})
            for: 10m
            labels:
              severity: warning
              category: storage
            annotations:
              summary: "Smart Array collector on proxmox has no fresh data"
              description: |
                The collector has not finished a run for 30 minutes, or node_exporter
                on proxmox is down. Check: systemctl status homelab-smart-array-collect.timer
                and journalctl -u homelab-smart-array-collect on the Proxmox host.

      # 2026-12-05: Watchtower ran no update session on dm or ds-1 from at least
      # 2026-10-04 until 2026-12-04 (HTTP_API_UPDATE turned off the schedule), and
      # nothing alerted. watchtower_scans_total stayed at 0. Both hosts run one
      # scheduled scan a day, so 36h without a scan means the schedule is broken.
      # resets() == 0 keeps a fresh restart (counter back to 0) quiet for 36h.
      # The offset term needs 36h of data, so a new instance stays quiet too.
      # Evidence: docs/operations/evidence/2026-12-05-watchtower-fork/README.md
      - name: watchtower
        interval: 5m
        rules:
          - alert: WatchtowerNoScan
            expr: |
              increase(watchtower_scans_total{job="watchtower"}[36h]) == 0
              and resets(watchtower_scans_total{job="watchtower"}[36h]) == 0
              and watchtower_scans_total{job="watchtower"} offset 36h
            for: 1h
            labels:
              severity: warning
              category: updates
            annotations:
              summary: "{{ $$labels.instance }} ran no update scan in 36 hours"
              description: |
                Watchtower on {{ $$labels.instance }} has not finished a scan for 36 hours.
                Opted-in containers no longer get image updates. Check the log for
                "Scheduling first run" and "Session done": docker logs watchtower.
          - alert: WatchtowerScannedNothing
            expr: watchtower_containers_scanned{job="watchtower"} == 0 and watchtower_scans_total{job="watchtower"} > 0
            for: 1h
            labels:
              severity: warning
              category: updates
            annotations:
              summary: "{{ $$labels.instance }} scanned 0 containers in its last run"
              description: |
                Watchtower on {{ $$labels.instance }} ran a scan but found no container
                with the label com.centurylinklabs.watchtower.enable=true. Check the labels
                and the Docker socket mount.
          - alert: WatchtowerScrapeDown
            expr: up{job="watchtower"} == 0
            for: 30m
            labels:
              severity: warning
              category: updates
            annotations:
              summary: "Prometheus cannot scrape {{ $$labels.instance }}"
              description: |
                The /v1/metrics scrape failed for 30 minutes. The container may be down,
                or the HTTP API token or endpoint list may be wrong.
  EOT
}
