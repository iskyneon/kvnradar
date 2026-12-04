# KVNRadar

![KVNRadar — Product Tour](assets/KVNRadar-v0.6.5-tour.gif)

**Self-hosted distributed infrastructure monitoring and network-blocking diagnostics.**

KVNRadar monitors reachability, DNS resolution, TCP connectivity, TLS, HTTP(S), content-transfer anomalies and network routes from multiple independent Linux locations. A central Python service coordinates lightweight Go agents, stores results in SQLite and provides an authenticated web dashboard. Agents pull tasks from central; no VPN or inbound agent listener is required.

![version](https://img.shields.io/badge/version-0.8.3-blue)
![platform](https://img.shields.io/badge/platform-Linux-informational)
![architecture](https://img.shields.io/badge/agent-amd64%20%7C%20arm64-informational)
![docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![self-hosted](https://img.shields.io/badge/deployment-self--hosted-success)

---

## Contents

- [Features](#features)
- [Architecture](#architecture)
- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Agent installation](#agent-installation)
- [Dashboard](#dashboard)
- [Reports](#reports)
- [Blocklist source management](#blocklist-source-management)
- [Inspect: on-demand diagnostics](#inspect-on-demand-diagnostics)
- [Screenshots](#screenshots)
- [Checks and status model](#checks-and-status-model)
- [Probe internals and DPI diagnostics](#probe-internals-and-dpi-diagnostics)
- [Agent synchronization and offline buffering](#agent-synchronization-and-offline-buffering)
- [Agent short names](#agent-short-names)
- [Languages and settings](#languages-and-settings)
- [Notifications](#notifications)
- [Alert rules and delivery failures](#alert-rules-and-delivery-failures)
- [Data retention and backups](#data-retention-and-backups)
- [Troubleshooting](#troubleshooting)
- [Configuration reference](#configuration-reference)
- [Security](#security)
- [Building and testing](#building-and-testing)
- [Repository layout](#repository-layout)
- [Compatibility and limitations](#compatibility-and-limitations)

## Features

| Area | Capabilities |
|---|---|
| **Distributed checks** | ICMP, DNS, TCP, TLS, HTTP/HTTPS, content-transfer diagnostics and traceroute from independent agents |
| **Monitoring lifecycle** | Add/edit hosts; pause or resume monitoring without deleting configuration or measurement history |
| **Overview** | Per-service state, interactive status/EXC filters, server-name search, RIP/RDO badges, agent checks, 24-hour timeline with local clock labels and **Details** dialog |
| **Reports** | Interactive 7/30/60-day monitoring statistics, per-agent SLA, blocklist observations, grouped outage episodes, resource rankings and CSV export |
| **Blocklists** | Independently maintained RIP (IP/CIDR) and RDO (domain) feeds; manage sources, trigger immediate rechecks and view current matches by resource display name |
| **RIP exclusions** | Per-resource `rip_exempt` produces blue `EXC` while retaining independent RDO checks |
| **Agents** | Two-character display labels, manual alias reset and agent removal with persistent Central-side access revocation |
| **Inspect** | On-demand central RIP/RDO lookup and one-time TCP, TLS, HTTPS and DPI / Content probes directly from Central or through a selected agent |
| **Interface** | English by default, Russian selectable; read-only runtime configuration and database maintenance status in Settings |
| **Database maintenance** | Scheduled SQLite `VACUUM` (24-hour default), database statistics and an explicitly confirmed **Clear History** action |
| **Notifications** | Optional Telegram Bot API, self-hosted Compass Userbot and SMTP email; persistent notification outbox |
| **Deployment** | Docker Compose central + Nginx TLS/Basic Auth; Go agents managed by systemd |
| **Privacy** | Local result storage and blocklist matching; monitored hostnames are not sent to blocklist-feed providers |

## Architecture

```mermaid
flowchart LR
  A1[Agent: site A] -->|HTTPS task sync :18080| N[Nginx TLS]
  A2[Agent: site B] -->|HTTPS task sync :18080| N
  A3[Agent: site C] -->|HTTPS task sync :18080| N
  Browser[Administrator] -->|HTTPS + Basic Auth :9443| N
  N --> C[Python central API]
  C --> DB[(SQLite)]
  C --> BL[Locally cached RIP/RDO lists]
  C -.->|Optional outbound alerts| TG[Telegram / Compass / Email]
```

- Agents **pull** work and submit results; central does not initiate connections to agents.
- The native Overview is rendered inside the authenticated admin UI. **There is no separate public status page in the standard Compose deployment.**
- The web dashboard and the agent API use different listening ports and authentication mechanisms.

## Requirements

- **Central:** Linux, Docker Engine + Docker Compose v2, OpenSSL and Python 3 for bootstrap; a trusted HTTPS certificate for production.
- **Agents:** Linux amd64 or arm64 with systemd, `iputils-ping`, `traceroute`, CA certificates, and outbound HTTPS to the central service on TCP 18080.
- **Building Go agents:** compatible Go toolchain as specified in `agent/go.mod`.
- **Ports:** TCP 9443 for the admin panel, 18080 for agent task sync, and optionally 18081 for agent binary distribution. The standard Compose file does not publish 443.

## Quick start

Clone the repository, then prepare local credentials and start the central services:

```bash
git clone https://github.com/iskyneon/kvnradar.git
cd kvnradar

 # Creates local config, randomized example-agent tokens,
 # HTTP Basic Auth credentials and a temporary self-signed certificate.
sudo ./scripts/setup-central.sh

 # Before production use, replace certs/fullchain.pem and certs/privkey.pem
 # with a trusted certificate for your actual central hostname.
sudo docker compose up -d --build
sudo docker compose ps
sudo docker compose logs --tail=100 central
```

The setup script creates `.env`, `config/agents.json`, `config/targets.json`, `auth/users` and `certs/` locally, with restrictive permissions. It prompts for an admin username/password and generates a temporary **14-day** certificate. The initial `config/agents.example.json` defines **two example agent IDs** (`agent-a`, `agent-b`) whose placeholder tokens are replaced with random ones. You can add your own agent IDs and unique tokens to `config/agents.json`.

**Note:** The sample certificate uses `radar.example.com`. Install a certificate trusted by your agents and browsers for the actual hostname *before* connecting them. Certificate verification should not be disabled.

| Endpoint | Address | Authentication |
|---|---|---|
| Administrative UI | `https://YOUR_HOST:9443/` | HTTPS + HTTP Basic Auth (`auth/users`) |
| Agent sync | `https://YOUR_HOST:18080/api/sync` | Per-agent token |
| Optional agent distribution | `https://YOUR_HOST:18081/agent/` | Binary downloads / SHA256 checksums |

The `auth/users` file is created automatically by `scripts/setup-central.sh` and mounted into Nginx through `compose.yaml`. Never commit it. Restrict TCP 9443 with a firewall or IP allowlist where possible.

Once started, use **Hosts → Add host** to configure monitored resources. Initial example targets are not live production services.

## Agent installation

Build the agent binaries:

```bash
./scripts/build-agents.sh
# dist/kvnradar-agent-linux-amd64
# dist/kvnradar-agent-linux-arm64
```

On the target agent server, provide its configured ID and token from the central server's `config/agents.json`. The local installer uses a prepared JSON configuration and the matching binary:

```bash
cp config/agent.example.json agent.json
# Set: agent, token, server (https://YOUR_HOST:18080)
sudo ./scripts/install-agent.sh dist/kvnradar-agent-linux-amd64 agent.json
sudo systemctl status kvnradar-agent
sudo journalctl -u kvnradar-agent -f
```

Use `kvnradar-agent-linux-arm64` on ARM64 hosts. Installed paths:

| Component | Path |
|---|---|
| systemd service | `kvnradar-agent.service` |
| Executable | `/usr/local/bin/kvnradar-agent` |
| Agent configuration | `/etc/kvnradar/agent.json` |
| Pending results and state | `/var/lib/kvnradar-agent` |

To use remote installation, first build and serve `agent-dist/` via port 18081; download and review `agent-dist/install.sh`, then run:

```bash
sudo bash install.sh --name example-agent \
  --server https://YOUR_HOST:18080 \
  --dist https://YOUR_HOST:18081/agent
```

The remote installer prompts for the token without echoing it and validates the downloaded binary against `SHA256SUMS`. These are **new-install** scripts; they do not automatically migrate older LG1 Watch services. Never place agent tokens in the repository.

## Dashboard

The authenticated administration interface uses a consistent white **page heading card** in Hosts, Agents, Blocklists, Inspect, History, Reports and Settings: title and short description on the left, with a primary action on the right where applicable (for example **Add host** or **Add source**). **Overview** retains its purpose-built compact **Services** header with server search and an interactive status legend; its desktop controls stay aligned in one row. All layouts support English, Russian and smaller screens.

The available sections are:

| Section | What you can do |
|---|---|
| **Overview** | View active service health, per-agent check results, RIP/RDO/EXC badges and a 24-hour timeline with local-time labels (every 3 hours on desktop, every 6 hours on narrow screens). Hover over a timeline square for its exact local date/time range and status; the last square shows the current overall service state. The status legend doubles as a filter (Operational, Degraded, Outage, No data, Excluded); click a selected status again to clear it. Search servers by name or description without altering monitoring. Use **Details** for history, checks and latency information. |
| **Hosts** | Use **Add host** to create a resource. Search/filter hosts, edit checks and assigned agents, set the RIP exception, or **Pause monitoring / Resume monitoring**. Delete a host when no longer needed. |
| **Agents** | Inspect agent activity, manage two-character **Short names**, restore **Auto**, or **Delete** an agent and revoke its Central access. |
| **Inspect** | Look up any hostname or IP against cached RIP/RDO lists. Without the agent option, Central runs TCP, TLS, HTTPS and DPI / Content checks immediately; with it, the selected agent receives a one-time queued task. |
| **Blocklists** | Manage downloaded IP/CIDR and domain sources, see current RIP/RDO matches and use **Check now** to rescan all enabled hosts against cached feeds. |
| **History** | Filter and inspect recorded measurements by resource. |
| **Reports** | Analyse RIP/RDO block observations, probe successes, failures and warnings, outage episodes and per-agent SLA across 7, 30 or 60 days; export filtered daily CSV summaries. |
| **Settings** | Switch English/Russian, inspect read-only runtime configuration and SQLite maintenance status, and explicitly clear stored history. |

**Pause vs delete:** Pausing sets `resources.enabled=false` and stops scheduling checks for that resource, including central RIP/RDO scans. The resource, check configuration, RIP exception setting and existing measurement history remain in SQLite. Resume enables monitoring again. The Overview intentionally shows active resources; paused resources remain manageable under Hosts → Disabled.

## Reports

The **Reports** section is a native part of the authenticated administration interface, sharing the application's navigation, localization and modal dialogs; it does not use an iframe or a standalone document. Its statistics come from the application's stored monitoring history, not external analytics or simulated data. Choose **7, 30 or 60 days**, a monitored resource, a probe agent and an optional server-name search. **Apply** updates the report; **Reset** restores the 30-day, all-resources and all-agents view. Clicking an agent in **Agent performance** also selects it. **Export CSV** downloads the daily statistics for the selected period and filters.

| Metric / view | Interpretation |
|---|---|
| **SLA** | **Successful checks ÷ (successful + warning + failed checks) × 100%**, calculated from recorded probe outcomes during the selected period. Missing measurements are not counted as either successes or failures |
| **Successful checks** | Probe measurements whose status starts with `OK_`, plus legacy `TLS_CERT_EXPIRING` results from successfully established TLS sessions |
| **Warnings** | Non-conclusive or advisory measurements such as `SHORT_RESPONSE`, `INCONCLUSIVE`, `NOT_TESTABLE` or `STALE` |
| **Outage episodes** | Consecutive failed measurements grouped for each agent, monitored resource and reachability check. This counts observed failure runs, not downtime minutes |
| **RIP / RDO block observations** | Each `BAN` in stored central RIP/RDO scan history contributes one observation for that check. Repeated `BAN` scans are not counted as distinct censorship incidents |
| **Check results by day** | The daily proportion of successful, warning and failed agent measurements |
| **Agent performance** | Total checks, results, SLA and a color-coded result distribution for each agent |
| **Most affected resources** | Resources ranked by the number of failed measurements under the chosen filters |
| **Recent notable events** | Observed failure/recovery transitions, warning transitions and new RIP/RDO BAN transitions. **Details** opens a centered Resource Insights-style dialog with event/outage/recovery/agent counts and a compact, time-ordered event list. The dialog supports Escape and Russian/English localization |

**Color semantics:** cherry/red indicates detected blocks and failed probes; amber indicates warnings; green denotes successful checks and SLA. Neutral gray indicates missing data. RIP/RDO scans run on **Central**, not on individual agents: the selected agent affects probe statistics but does **not** change central blocklist observations.

Data are read from SQLite `measurements` and `central_resource_check_history`. Daily CSV exports contain aggregated rows by date, resource and agent; the file contains no tokens, passwords or raw probe payloads. Deleted resources and purged history cannot be reconstructed by Reports. The first failed observation within a period can start an episode even when an earlier failure occurred before the period boundary.

## Blocklist source management

Blocklist source settings are stored in **SQLite**, not in `.env` or a hardcoded Python source list. The Blocklists editor supports:

- **Add source** — supply a unique source ID, feed type (`Domain` or `IP/CIDR`) and HTTPS feed URL.
- **Edit** — change the source definition and enabled state.
- **Enable / Disable** — exclude a feed temporarily without deleting its configuration.
- **Update now** — request an immediate feed refresh.
- **Check now**, beside **Host matches** — recheck every enabled monitored host against the currently cached RIP/RDO feeds without downloading new lists. The UI displays progress and updates the matches when scanning finishes.
- **Delete** — remove a feed from the active configuration.

The initial Antifilter domain/CIDR sources are inserted on first migration, and then treated as editable sources. A deleted source is not recreated at each restart. The central scanner combines all enabled cached feeds of each type. A failed refresh retains the previously downloaded valid data; the source displays an error. Source changes trigger central checking without waiting for the next regular scan.

**Fetch restrictions:** only HTTPS feeds on port 443, with validation of public destination IPs. The downloader rejects local/private destinations, URL credentials and redirects; environment HTTP proxies are not used. The response size is capped at 256 MiB. Source URLs must therefore be publicly reachable HTTPS endpoints; an internal-only feed is not supported by this downloader.

The **Host matches** table uses the central RIP/RDO scan results (`central_matches`) rather than combining those results with the legacy `blocklist_hits` records. It shows resource **Display Name**, `RIP` or `RDO`, source, matched entry and last check; the Matches counter uses this same set of displayed records. An absent match does not prove that a resource is reachable from a given agent location.

**Data privacy:** KVNRadar downloads feed files and performs membership checks locally. It does **not** send monitored resource names or IPs as feed lookup requests. A host's normal DNS queries may still leave the configured resolver.

## Inspect: on-demand diagnostics

**Inspect** lets an administrator diagnose an arbitrary **hostname or IP address without adding it to Hosts or changing existing monitoring**.

1. Open **Inspect**, enter a hostname/IP and the target port (`443` by default), then select **Inspect host**.
2. The central server immediately checks the host against **locally cached, enabled RIP (IP/CIDR) and RDO (domain) feeds**. Results include `OK`, `BAN` or `UNKNOWN`, matched sources/CIDRs/domains and resolved IP addresses when available. Inspect does **not** refresh external feeds for each request.
3. With the agent option **off**, Central immediately schedules all four connectivity probes: **TCP**, **TLS**, **HTTPS** and **DPI / Content**. They run in a bounded background worker, use the selected port and HTTPS path `/`, and report results as each check completes. Central probes allow only public destination IP addresses (no loopback, private or special-purpose ranges), use validated TLS certificates, do not follow redirects and limit DPI reads to **64 KiB**.
4. Enable **Run probes from a selected agent instead of Central** to send a one-time task through the agent's normal sync channel. Choose the agent and one or more of the four checks; these agent probes may reach private networks according to that agent's routing.
5. Results are persisted in SQLite and remain visible under **Recent inspections**. Central tasks show a running state while the worker executes the probes. Agent tasks show **Queued → Sent to agent → Completed**, or **Timed out** if the agent fails to return in time. Agents pull their tasks through `/api/sync`; Central never opens an inbound connection to them.
6. Each result includes the check status, duration, bytes, HTTP status when applicable and errors. The page also displays the **15 most recent inspection requests**.

Agent jobs expire after **30 minutes**. An agent can have at most **three** pending inspection requests, preventing the one-shot queue from growing without limit. A `BAN` match is a blocklist observation, not proof of censorship or a failed network connection. The selected remote probe checks actual connectivity from **that agent's location**, which can differ from central.

## Screenshots

The product tour and screenshots use **illustrative monitoring data** rendered from KVNRadar's current interface. No production servers, credentials or customer information appear in these images.

| Section / capability | Screenshot |
|---|---|
| Overview | [Service health, status legend and timeline](assets/screenshots/01-overview.png) |
| Resource Insights | [Latency, checks and measurement history](assets/screenshots/02-resource-details.png) |
| Hosts | [Monitored resources](assets/screenshots/03-hosts.png) · [Pause / Resume controls](assets/screenshots/04-host-controls.png) · [Add host](assets/screenshots/05-add-host.png) |
| Agents | [Agent health, short names and management](assets/screenshots/06-agents.png) |
| Blocklists | [RIP/RDO sources](assets/screenshots/07-blocklists.png) · [Add source](assets/screenshots/08-add-source.png) · [Host matches and immediate check](assets/screenshots/09-host-matches.png) |
| Inspect | [Central probes](assets/screenshots/10-inspect-central.png) · [Agent probes](assets/screenshots/11-inspect-agent.png) · [Queued task](assets/screenshots/12-inspect-queued.png) · [Inspection results](assets/screenshots/13-inspect-results.png) |
| History | [Recorded measurements](assets/screenshots/14-history.png) |
| Reports | [Blocks, outages, success rates and SLA](assets/screenshots/15-reports.png) · [Event history dialog](assets/screenshots/16-reports-details.png) |
| Settings | [Runtime configuration and SQLite maintenance](assets/screenshots/17-settings.png) · [Russian-language interface](assets/screenshots/18-russian.png) |

## Checks and status model

| Check | What it tests |
|---|---|
| PING | ICMP responsiveness |
| DNS | DNS lookup from agent locations |
| TCP | TCP connection to the configured host/port |
| TLS | TLS connection/handshake |
| HTTP / HTTPS | HTTP service reachability and status |
| DPI / Content | Content transfer amount, truncation and short-response anomalies |
| TRACE | Traceroute from agent locations |
| RIP | Central IP/CIDR feed matches for the host or its resolved IP addresses |
| RDO | Central domain feed matches |

RIP and RDO execute centrally, separately from agents, and Inspect can query those cached lists on demand. They can show `OK`, `BAN` or an unknown state; RIP additionally supports blue `EXC` when `rip_exempt` is enabled. **A blocklist match is a diagnostic observation, not evidence by itself of censorship or a specific connectivity failure.** RIP/RDO findings do not change availability (`Healthy`, `Degraded`, `Outage`, `No data`).

HTTP and HTTPS destinations are configured per check, including ports and paths. Checks can be enabled or disabled independently on each host.

## Probe internals and DPI diagnostics

Individual checks are enabled per resource. Plain HTTP (`http_plain`) and HTTPS (`http_status`) use the agent's status-only HTTP probe, with different URL schemes. `http_content` runs an HTTPS transfer probe that reads up to the required `min_bytes` (default **65,536 bytes**) in **one request**. HTTP redirects are not followed: a status-only response in the **200-399** range is successful even if a subsequent redirect destination is unreachable.

The content probe records received bytes, the advertised Content-Length, HTTP status, duration and milestone timings (`milestones_ms`) as it crosses **4, 8, 16, 20, 32, 64 and 128 KiB**. Not all thresholds will be reached by every probe.

| Probe result | Meaning |
|---|---|
| `OK_FULL` | Received at least the requested byte count |
| `SHORT_RESPONSE` | Response ended cleanly but with fewer than the requested bytes; this may be normal for small objects |
| `PARTIAL_TRANSFER` | Transfer was interrupted or failed before the requested bytes arrived |
| `TRANSFER_TIMEOUT` | Transfer timed out before reaching the requested bytes |
| `STALL_16K` | Timeout after approximately 12-24 KB was received |
| `CONTENT_MISMATCH` | Optional SHA-256 comparison failed after enough bytes were received |
| `HTTP_STATUS` | HTTP status outside the accepted 200-399 range |
| `HTTP_CONNECT_FAIL` | HTTP connection/request failed before a valid response |

**Intentional alert policy:** `SHORT_RESPONSE` is shown as a warning in the dashboard but is treated as **non-alerting** by the incident notification logic. This is by design, not an omitted notification. A short legitimate response or a `STALL_16K` observation alone is not conclusive proof of network censorship.

A successful TLS handshake reports `OK_TLS`. The agent includes the certificate expiration date (`cert_expires_at`) and remaining days (`cert_days_left`) in the probe details, even when the certificate expires within **14 days**. Near-expiry certificates do not by themselves change the TLS availability status or generate a failure alert. Historical `TLS_CERT_EXPIRING` results from older agents are interpreted as successful reachability checks. An invalid or expired certificate can still cause `TLS_FAIL`. ICMP uses two sequential pings. Traceroute is limited to **12 hops**.

## Agent synchronization and offline buffering

The Go agent always initiates communication with Central: it first sends pending measurements to `POST /api/sync`, receives its current tasks, runs checks that are due, writes results to local state, then sleeps. New probe results are therefore usually delivered at the **next** sync rather than immediately after the check.

- `sync_seconds` is clamped to a minimum of **60 seconds**; the sample configuration commonly uses 300. Individual checks have their own intervals.
- Pending events and last-run timestamps are durably saved in `state.json` inside `state_dir`. A network failure or ordinary process restart does not discard them. Do not delete this file while diagnosing missing deliveries.
- Each sync submits **at most 100 pending events**, not a 100-event total storage limit. Central returns `accepted` IDs; the agent removes acknowledged events and retains the rest for later syncs. Central rejects requests containing more than 100 events.
- Dashboard agent online status is based on the last successful sync (approximately **10 minutes** of freshness). An offline indicator **does not currently trigger an independent offline-agent notification**.

The control connection uses HTTPS with **TLS 1.3 only** (plain HTTP is accepted only for loopback testing). The agent supports an additional trusted root via `ca_file`. These control-plane rules do not impose TLS 1.3 on every monitored endpoint. The default Nginx deployment uses the same certificate on ports **9443**, **18080** and **18081**; renewals must preserve trust at all three endpoints.

## Agent short names

Each agent has an immutable technical ID used for authentication, assignments and history. KVNRadar automatically derives a **two-character uppercase display label from the first two Latin letters** of the ID. For example, `hetzner` → `HE`, `edge-west` → `ED` and `node-1` → `NO`.

Under **Agents → Short name**, enter a custom two-character label and click **Save**, or click **Auto** to restore the generated label. Manual duplicates are rejected; automatic duplicates may still occur and can be resolved by customizing one of them. The short label appears across the dashboard but does not change the agent ID or token.

**Delete** removes the agent from the active registry and saves a persistent revocation in Central SQLite. The agent's future synchronization attempts are rejected even if its token remains in the read-only `config/agents.json`. Historical measurements and host definitions are preserved; pending Inspect tasks assigned to the agent expire. To decommission completely, also remove its token from the private `config/agents.json` and stop the agent service. Reusing a revoked ID requires an explicit database-level revocation reset; deleting and re-adding the token alone does not restore access.

## Languages and settings

English is the default dashboard language. The language selector under **Settings → Interface language** offers **English** and **Русский**. The choice is stored in the current browser's localStorage, and changing it does not change other administrators' settings.

The **Settings → Runtime configuration** panel is read-only. It shows a restricted set of non-secret values and whether supported notification integrations are configured. It does not expose `.env` contents, agent tokens, authentication passwords, API keys, group/chat identifiers or private URL paths/query parameters.

The **Database maintenance** panel shows the configured VACUUM interval, last successful run, allocated SQLite database size, unused database pages, total stored history rows and current VACUUM state/error. The interval is configured in the central service environment, **not** through the UI. The red **Clear History** button asks for confirmation before permanently deleting measurement records, central RIP/RDO check history, Inspect jobs and notification-delivery failures. It keeps resources, blocklist sources, current central checks, settings and the notification outbox. Clearing the history requests a subsequent VACUUM to reclaim freed pages; it does not guarantee that the database file shrinks immediately. This action cannot be undone without a backup.

## Notifications

Three independent notification channels — **Telegram, Compass Userbot and Email (SMTP)** — use the persistent SQLite outbox and retry failed deliveries. Email sends responsive KVNRadar-branded HTML with a plain-text alternative. It distinguishes alerts, recoveries and blocklist changes. Configure these in the local `.env`:

```dotenv
COMPASS_BASE_URL=
COMPASS_BOT_TOKEN=
COMPASS_GROUP_ID=
TELEGRAM_TOKEN=
TELEGRAM_CHAT_ID=
TELEGRAM_API_BASE_URL=https://api.telegram.org

# Email: leave SMTP_HOST/FROM/TO blank to disable.
SMTP_HOST=smtp.example.net
SMTP_PORT=587
SMTP_TLS_MODE=starttls
SMTP_USERNAME=monitor@example.net
SMTP_PASSWORD=REPLACE_WITH_PRIVATE_PASSWORD
SMTP_FROM=monitor@example.net
SMTP_TO=admin@example.net,ops@example.net
SMTP_TIMEOUT=15
SMTP_DASHBOARD_URL=https://radar.example.net:9443/#overview
```

When configured, messages may contain hostnames, IP addresses and incident details. Sending to Telegram, Compass or an SMTP provider shares those fields with the respective provider. Email uses verified TLS (`starttls` for port 587 or `ssl` for port 465); unencrypted SMTP is deliberately unsupported. `SMTP_USERNAME` and `SMTP_PASSWORD` are either both set or both empty. Use an app password when the server requires authentication. Recipients are comma-separated and never sent to the read-only Settings API. The optional `SMTP_DASHBOARD_URL` must be an HTTPS dashboard URL without credentials or query parameters.

**Email preview:** open [`assets/email-alert-preview.html`](assets/email-alert-preview.html) locally to inspect the sample template. The email contains event details, a colored severity label and an optional dashboard link; the actual email is rendered dynamically from the notification event. Configure `.env` and rebuild/recreate `central` to activate SMTP. Existing Telegram and Compass integrations remain unchanged. `TELEGRAM_API_BASE_URL` may be set to a trusted compatible HTTPS endpoint. Do not store actual notification credentials in GitHub. Restart `central` after modifying `.env`.

## Alert rules and delivery failures

Notifications are generated on meaningful **per-agent, per-check status transitions**, not for every periodic sample. Central RIP/RDO matches can produce separate blocklist-change notifications. There is no acknowledgement/escalation workflow or time-triggered offline-agent incident in the current code. `SHORT_RESPONSE` is intentionally in the non-alerting group, although it is a yellow warning in the UI.

The SQLite `outbox` dispatcher checks for due messages approximately **every 10 seconds**, processing up to **10** per pass. Successful deliveries receive a `delivered_at` timestamp. If a channel is not configured, its message remains queued and is reconsidered in **one hour**. For actual delivery errors, retry delay is `min(3600, 30 * 2**min(attempts, 7))` seconds: first failure **60 s**, then **120 s**, **240 s**, and so on, capped at **one hour**.

**History -> Notification delivery failures** records only failed Email, Telegram and Compass delivery attempts. The view shows up to **250 newest entries**, with **15 per page**; the database keeps up to **5,000** failure rows. Stored fields are time, channel, outbox ID, attempt number and exception **type**, not the message body or potentially sensitive exception text. Successful deliveries are not listed. No visible failures does not imply all channels are configured or an incident was generated.

## Data retention and backups

SQLite is stored in the persistent Compose-mounted `./data` directory. The application does not apply a general age-based pruning policy to regular measurements or delivered `outbox` entries. Monitor its size and free disk space.

By default the central service schedules a SQLite `VACUUM` every **86,400 seconds (24 hours)**. Set `SQLITE_VACUUM_INTERVAL_SECONDS=0` in the local `.env` to disable scheduled runs. The setting is read on service startup, so recreate the central container after changing `.env`. VACUUM rebuilds the database and may reclaim space from *previously deleted* records; **it does not delete live history or enforce a retention period**. Reserve additional free disk space before large VACUUM operations. The Settings page reports the last successful run and any recorded error.

**Clear History** is a separate, destructive administrative operation in Settings. It removes the stored history categories identified below (including pending Inspect jobs), but not configured hosts, current central RIP/RDO results, feed definitions or the notification outbox. It also triggers a VACUUM attempt. On large databases the deletion may take time and affect requests; take a consistent backup before using it.

| Category | Current behavior |
|---|---|
| Regular `measurements` | No automatic age-based pruning; removed by **Clear History** |
| Central RIP/RDO check history | Pruned after **90 days** during central checks; **Clear History** removes remaining history. Reports can analyse at most **60 days** of this history |
| Failed notification deliveries | Latest **5,000** retained in SQLite; latest **250** displayed; **Clear History** removes these rows |
| UI measurement history | At most **250** selected records, **15 per page**; a display/query limit, not database retention |
| Inspect jobs | Automatically expire; **Clear History** deletes stored jobs, including pending ones |
| `outbox` (delivered and pending) | No general age-based deletion in the dispatcher; preserved by **Clear History** |
| Agent pending queue | Persisted locally; at most **100 submitted per sync**, not a local-storage cap |

Back up SQLite with its **online backup API**, or stop the Central container before copying database files; an arbitrary live-file copy may be inconsistent. Preserve `.env`, `config/agents.json`, `auth/users`, and any active TLS certificate/private key required for restoration. Backups contain credentials and operational details: restrict access, never commit them to GitHub, and test restoration on an isolated instance.

A resource's `public` field is stored in SQLite, but enabling it does **not** publish a page in the standard Compose deployment. The Overview remains within the authenticated admin UI.

## Troubleshooting

Check container status and recent Central/Nginx logs:

```bash
docker compose ps
docker compose logs --tail=100 central
docker compose logs --tail=100 nginx
```

On an agent host:

```bash
sudo systemctl status kvnradar-agent
sudo journalctl -u kvnradar-agent -n 100 --no-pager
```

- **No agent measurements:** verify the exact agent ID and token in local config, the Central URL `https://YOUR_HOST:18080`, outbound firewall rules, TLS trust, `sync_seconds` and writable `state_dir`. Events produced after a sync are not transmitted until a later cycle.
- **TLS handshake or verification errors:** verify the hostname, certificate chain and trusted issuer on the agent. Use `ca_file` for a private CA where appropriate; do not permanently disable TLS verification.
- **Missing alerts:** first check whether a status transition is eligible; `SHORT_RESPONSE` is intentionally non-alerting and a disconnected agent does not generate a separate timed alert. Then check private `.env` channel configuration, the History failure panel and Central logs.
- **Blocklist errors:** fetch URLs must be publicly reachable HTTPS endpoints on TCP 443. Private targets and redirects are rejected; failed downloads retain previous valid cached data. **Check now** reruns host matching against cached lists; use **Update now** on a feed to download fresh entries first.
- **Central Inspect cannot probe an address:** Central direct TCP/TLS/HTTPS/DPI checks refuse non-public IP destinations. Use an authorized agent in that network for private targets. Agent tasks may take several sync cycles.
- **Removed agent still attempts sync:** the registry revocation is persistent; Central rejects the old token even if the agent binary and configuration remain on its host. Stop the agent service and remove the retired token from the local private credentials.
- **Incomplete History:** a paused check, offline agent or stale sample is different from a 250-record UI history limit. The underlying measurements may still be in SQLite. **Clear History** permanently deletes the stored history categories described above.
- **Reports show fewer checks than expected:** statistics include only stored measurements within the selected 7/30/60-day period. Missing agent uploads, removed resources, and cleared history cannot be counted. Central RIP/RDO data comes from separate scan history, independently of the agent filter.
- **Large database / slow Settings:** VACUUM reclaims unused pages but does not prune active measurements. Inspect the maintenance statistics, allow free space for SQLite rebuilding, and back up before clearing history. The current maintenance status request counts rows in history tables, which can be expensive on large databases.
- **VACUUM errors:** inspect **Settings → Database maintenance** and `docker compose logs --tail=100 central` for `SQLite VACUUM failed`. Check disk space and concurrent database activity.

Central implements `/health`, but the standard Nginx **agent-sync port** exposes only `/api/sync`; do not assume `/health` is publicly available on port 18080.

## Configuration reference

| Setting | Purpose |
|---|---|
| `.env.example` | Non-secret template for optional notifications and tuning; copy to `.env` locally |
| `config/agents.example.json` | Sample agent IDs with dummy tokens; local setup generates real tokens |
| `config/agent.example.json` | Single-agent configuration template |
| `config/targets.example.json` | Legacy initial target manifest; use Hosts in the UI to configure resources |
| `deploy/nginx.conf` | Nginx TLS, Basic Auth and agent distribution endpoints |
| `CENTRAL_BLOCKLIST_INTERVAL=300` | Regular central RIP/RDO matching interval, in seconds (minimum 60) |
| `BLOCKLIST_UPDATE_SECONDS=21600` | Remote blocklist download interval, in seconds (minimum 900) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_TLS_MODE` | SMTP host, port and TLS mode for the optional Email channel |
| `SMTP_FROM`, `SMTP_TO` | Sender and comma-separated recipients, excluded from Settings API |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | Optional SMTP authentication, stored only in `.env` |
| `SMTP_DASHBOARD_URL` | Optional HTTPS link in alert email |
| `BLOCKLIST_RESOLVE_DNS=0` | DNS resolving in the additional Blocklist Hits path; **does not** disable resolution by the main RIP/RDO scanner |
| `SQLITE_VACUUM_INTERVAL_SECONDS=86400` | Seconds between scheduled SQLite VACUUM operations (24-hour default; `0` disables scheduling). Does not delete history |

**Important:** `BLOCKLIST_RESOLVE_DNS` applies only to the auxiliary `blocklist_hits` matching path. The main RIP check has its own DNS-resolution behavior. Source URLs are edited in **Blocklists**, not through `.env`. The **Host matches** table displays central RIP/RDO results rather than auxiliary hits.

## Security

- **Keep private:** `.env`, `auth/users`, `config/agents.json`, per-agent `agent.json`, `certs/privkey.pem`, SQLite databases, cached blocklists and backups.
- Use a **different long random token for every agent**. A display short name never becomes an authentication identity. Removing an agent revokes the ID in Central's database but does not rewrite the read-only credentials file; decommission retired tokens separately.
- Protect the admin service on TCP **9443** using HTTPS, Basic Auth and, preferably, firewall/IP restrictions. The dashboard, Reports API and CSV export have no MFA or separate user roles.
- Use trusted TLS certificates for both browser and agent connections; do not disable peer verification in production.
- Remember that optional notification integrations send incident fields to their configured destination.
- The standard deployment does not publish a public status page; do not expose a separate unauthenticated deployment inadvertently.
- Central's direct Inspect network probes connect only to public IP addresses and do not follow HTTP redirects. Restrict admin access because Inspect still initiates outbound connections.

## Building and testing

```bash
python3 -m compileall -q central
node --check central/static/app.js
node --check central/static/private-overview.js
python3 -m unittest discover -s tests -p 'test_*.py'
./scripts/build-agents.sh
python3 tests/smoke.py
python3 scripts/check-release.py .
```

For Reports frontend checks, run `node --check central/static/reports.js`; its CSS is scoped to the Reports page and event details open through the shared native dialog. Node.js is needed for optional local syntax checking only; it is **not** required to run the central container or to install an agent. The end-to-end `tests/smoke.py` script builds and launches the Go agent, Python Central service and a temporary local HTTPS fixture. It exercises full, short and interrupted responses, pending-event persistence, agent restart, Central acknowledgements and SQLite storage. It requires Go 1.23+ and OpenSSL. Tests use only local fixtures and cannot validate real-world network censorship behavior.

## Repository layout

```text
kvnradar/
├── agent/                 Go agent source
├── agent-dist/            Optional HTTPS agent installation and generated distribution files
├── central/               Python API, dashboard, blocklist download and matching
│   └── static/            CSS, JavaScript, localization and native Overview
├── config/                Sanitized configuration templates
├── deploy/                Nginx and systemd service files
├── scripts/               Bootstrap, build and release-audit scripts
├── tests/                 Unit and smoke tests (including Inspect)
├── assets/                Screenshots and product-tour GIF
├── compose.yaml           Central + Nginx deployment
├── .env.example           Environment template (no secrets)
├── .gitignore             Runtime / credential exclusions
└── README.md
```

## Compatibility and limitations

- Agent results represent the specific networks where agents run, not the availability from every ISP or country.
- Partial HTTP transfers, DNS failures or RIP/RDO matches are indicators requiring further investigation, not definitive identification of a blocking mechanism.
- A fresh installation requires credentials, a valid HTTPS certificate and manual configuration of monitored hosts and agent IDs.
- Scheduled VACUUM does not impose a measurement-retention limit. **Clear History** deletes stored inspection jobs as well as other history; protect the administrative UI and keep restorable backups.

## License

Apache-2.0
