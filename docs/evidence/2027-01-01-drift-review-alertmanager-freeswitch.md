# Drift review: Alertmanager, FreeSWITCH, and FECTI local leftovers

- Collected: 2027-01-02 04:22 to 04:33 UTC (2027-01-01 21:22 to 21:33 MST)
- Baseline commit: `5a9c42a` (`origin/main`)
- Scope checked: Portainer Terraform plan against live state, live Alertmanager API on `192.168.59.27` and `192.168.4.238`, live FreeSWITCH on `dockerserver-2`, Vault metadata and secret hashes for `secret/homelab/freeswitch`, local paths `~/dev/AI/fecti-votes`, `~/dev/AI/scripts/tor-url-poll.sh`, and `~/.local/state/tor-url-poll`.
- Scope not checked: Callcentric web portal settings, external SIP call test, other Terraform roots (`cloudflare`, `vault`).

## Direct observations

### 1. Portainer Terraform plan on clean `main` (`5a9c42a`)

Command:

```bash
terraform plan -no-color -state="$R/terraform/portainer/terraform.tfstate" -out=/tmp/review-drift.plan
```

Result: `Plan: 0 to add, 2 to change, 0 to destroy.`

1. `portainer_stack.alertmanager_1`: `stack_file_content` differed on three `repeat_interval` lines.
   - Live (`alertmanager-1`): default `24h`, critical `4h`, warning `24h`.
   - `main`: default `4h`, critical `1h`, warning `6h`.
2. `portainer_stack.freeswitch`: `stack_file_content` differed on one line in `sip_profiles/external/callcentric.xml` (`password` for `username="17778306624"`).

### 2. Alertmanager live cluster state

Command:

```bash
curl -s -m5 "http://192.168.59.27:9093/api/v2/status"
curl -s -m5 "http://192.168.4.238:9093/api/v2/status"
```

Result:

- `alertmanager-1` (`192.168.59.27`, `dockerserver-1`): `cluster: ready, peers: 2`, `repeat_interval` is `1d` (default), `4h` (critical), `1d` (warning).
- `alertmanager-2` (`192.168.4.238`, NAS inside `prometheus-2`): `cluster: ready, peers: 2`, `repeat_interval` is `4h` (default), `1h` (critical), `6h` (warning).
- The two HA peers ran mismatched repeat intervals.

### 3. FreeSWITCH live gateway and Vault hashes

Commands (redacted, SHA-256 prefixes only, no secrets printed):

```bash
vault kv metadata get secret/homelab/freeswitch
ssh dockerserver-2 'docker exec freeswitch fs_cli -H 127.0.0.1 -P 8021 -p "$FS_PASS" -x "sofia status gateway callcentric.com"'
ssh dockerserver-2 'ls -la /nfs/dockermaster/docker/freeswitch/config/sip_profiles/external/callcentric.xml'
```

Result:

- Vault `secret/homelab/freeswitch` has three versions:
  - v1 (`2026-04-09T16:46:02Z`): `cc_password` `sha256[:12]=f5b3fa362ebe` (13 chars).
  - v2 (`2026-11-27T07:30:30Z`): `cc_password` `sha256[:12]=f5b3fa362ebe` (13 chars).
  - v3 (`2026-11-27T08:18:56Z`): `cc_password` `sha256[:12]=62d764c5615d` (18 chars).
- Live container `/etc/freeswitch/sip_profiles/external/callcentric.xml` matches NFS byte-for-byte, modified `2026-11-27 07:39 UTC`, and holds `sha256[:12]=f5b3fa362ebe` (Vault v1 and v2).
- Terraform state for `portainer_stack.freeswitch` also holds `sha256[:12]=f5b3fa362ebe` (Vault v1 and v2).
- Live `sofia status gateway callcentric.com` at `2027-01-02 04:30 UTC`:
  - `State: REGED`
  - `Status: UP (ping)`
  - `Uptime: 28355s`
  - `Expires: 1800`
- No SIP `401` or `403` authentication errors appeared in container logs. Timeouts at `19:27` to `19:58 UTC` on `2027-01-01` matched the pfSense outage window.

### 4. Local FECTI prototype and `tor-url-poll.sh`

- `~/dev/AI/fecti-votes`: all seven source and snapshot files matched `origin/main:archive/2027-01-01-fecti-votes/prototype/`. Four code files matched byte-for-byte. Three vote files differed only by pre-commit line-ending and JSON key formatting. Only `htmx.min.js`, `serve.log`, and `__pycache__` were outside the archive.
- `~/dev/AI/scripts/tor-url-poll.sh`: contains zero FECTI strings. It is a generic Tor URL polling script.
- `~/.local/state/tor-url-poll/fecti.cecierj.edu.br-mostra-2026-votar-3440`: 98 MB runtime state directory (97 MB Tor data plus logs) whose `url` file pointed at `https://fecti.cecierj.edu.br/mostra/2026/votar/3440`. No `tor-url-poll` process was running.

## Historical records

- Unmerged commit `bce0706` (`2026-07-19`, branch `feat/pfsense-p2p-scavenger-shaper`) changed `repeat_interval` in `terraform/portainer/locals.tf` from `4h / 1h / 6h` to `24h / 4h / 24h` to reduce Telegram alert flooding. That change had been applied live to `alertmanager-1` but never merged into `main`.
- PR #205 (`2026-11-27`) rebuilt FreeSWITCH after a compromise. A follow-up comment noted that the owner changed the Callcentric password in the portal and wrote v3 to Vault, and that apply was held because of NAS link packet loss.

## Hypotheses and unknowns

- Hypothesis for FreeSWITCH: on `2026-11-27`, the Callcentric portal change may have updated the web account password rather than the SIP password for extension `17778306624`, or the SIP password change did not take effect.
- Unknown: we cannot verify Callcentric portal settings from the homelab. Because live SIP registration succeeds with Vault v1/v2, applying Vault v3 without checking the Callcentric portal first risks breaking SIP registration. At the same time, v1 equals v2, so the pre-compromise SIP password appears still active at Callcentric.

## Actions taken and held

- Alertmanager: update `terraform/portainer/locals.tf` to `24h / 4h / 24h` via PR, merge, and apply `portainer_stack.prometheus_2` from merged `main` so both HA peers match `main`.
- FreeSWITCH: held. Do not apply until the owner checks or updates the SIP password in the Callcentric portal.
- Local cleanup: deleted `~/dev/AI/fecti-votes`, deleted `~/.local/state/tor-url-poll/fecti.cecierj.edu.br-mostra-2026-votar-3440`, and kept the generic script `~/dev/AI/scripts/tor-url-poll.sh`.
