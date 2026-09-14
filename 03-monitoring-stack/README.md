# 03 — Linux-Based Network Monitoring Stack

Prometheus + Grafana + snmp_exporter on a Linux host, polling the switch fleet
over SNMP, with alert rules that say what to *do* and a runbook for every one of
them.

## Why this project

"I installed Linux" is not a Linux skill. Running a service on Linux that other
people depend on is. This is that project: systemd/Docker service management,
firewall rules, a network daemon's config, disk sizing, backups, and the part
most home labs skip — deciding what deserves to wake someone up at 3am.

It also closes the loop on the other two projects. Project 01 provisions a
switch, project 02 verifies its config is correct, and this one tells you whether
it is still healthy six months later.

## What's here

| Path | Purpose |
|---|---|
| `docker-compose.yml` | The whole stack, image tags pinned |
| `prometheus/prometheus.yml` | Scrape config, including the SNMP relabel pattern |
| `prometheus/rules/network.rules.yaml` | 17 alert rules, each with a runbook link |
| `prometheus/rules/recording.rules.yaml` | Utilization and error-rate expressions, written once |
| `prometheus/targets/*.json` | file_sd targets — **generated**, do not hand-edit |
| `snmp-exporter/snmp.yml` | Hand-trimmed, readable module definitions (IF-MIB + Cisco health + PoE) |
| `snmp-exporter/generator.yml` | The real source, for when you need OIDs that are not in the trimmed file |
| `alertmanager/alertmanager.yml` | Routing, grouping, and inhibition |
| `blackbox/blackbox.yml` | ICMP and SSH-banner probes |
| `grafana/dashboards/*.json` | Fleet overview and per-switch drill-down, provisioned from git |
| `scripts/gen_targets.py` | Generates targets from **project 02's inventory** |
| `scripts/verify_stack.sh` | Health check that follows the data flow, so the first failure is the cause |
| `docs/RUNBOOK.md` | Deployment, sizing, adding devices, upgrades, backup |
| `docs/ALERT-RESPONSE.md` | What to do about every alert this stack can raise |

## Quick start

```bash
cp .env.example .env && $EDITOR .env      # GRAFANA_ADMIN_PASSWORD
python3 scripts/gen_targets.py            # inventory -> scrape targets
docker compose up -d
./scripts/verify_stack.sh 10.20.10.11
# Grafana at http://<host>:3000 -> Dashboards -> Network
```

## The part worth understanding: how Prometheus polls SNMP

Prometheus does not speak SNMP. It scrapes `snmp_exporter` over HTTP and passes
the device address as a query parameter, and a relabel block is what turns one
into the other:

```
Prometheus --HTTP GET /snmp?target=10.20.10.11&module=if_mib--> snmp_exporter
                                                                    |
                                                              SNMP GETBULK
                                                                    v
                                                              the switch
```

```yaml
relabel_configs:
  - source_labels: [__address__]      # starts as the device IP
    target_label: __param_target      # becomes ?target=
  - source_labels: [__param_target]
    target_label: instance            # keep a readable label
  - target_label: __address__
    replacement: snmp-exporter:9116   # the thing actually scraped
```

Once that clicks, the rest of the exporter ecosystem (blackbox, ipmi, and every
multi-target exporter) works the same way.

## One inventory, not three

`scripts/gen_targets.py` generates the scrape targets from
`02-network-automation/inventory/lab.yaml`. Adding a switch is one edit, in one
file, and `--check` fails CI if someone adds a device without regenerating.

A monitoring system with its own private device list is a monitoring system that
silently stops covering the switch racked last Tuesday — and nobody finds out
until it fails and nothing alerts.

## Alerting philosophy

The rules encode a few opinions that are worth defending out loud:

1. **Two severities.** `critical` wakes someone up; `warning` is a daytime task.
   There is no severity that means "ignore", because that is what a whole team
   starts doing to a channel that cries wolf.
2. **Edge access ports are not alerted on link state.** A user unplugging a
   laptop is not an incident. 1,100 of those a day is how a team learns to filter
   the entire alert channel to trash. Uplinks and trunks are alerted; edge ports
   are graphed.
3. **`for:` durations are long enough to survive a blip.** Interfaces flap,
   scrapes miss, devices reboot on purpose.
4. **Inhibition is configured.** One dead switch produces one notification, not
   the fifty its interfaces would generate.
5. **Every alert has a runbook link, and every link resolves.** An alert that
   does not tell you what to do is a notification.
6. **The stack watches itself.** `NoAlertsEvaluated` and
   `PrometheusTargetScrapeSlow` exist because a monitoring system failing
   silently is the worst failure mode available — everything looks green.

## `ifindex persist`, and why it is in project 02's baseline

Without `snmp-server ifindex persist`, a switch reassigns ifIndex values on
reload or module insertion. Every graph keeps drawing — pointed at a different
physical port than it was yesterday.

There is no alert for this. Nothing breaks. Your history just becomes quietly
wrong, and you find out when you use a six-month-old graph to make a decision.
That is why the setting is enforced in project 02's compliance policy rather than
noted here as a suggestion.

## Skills this demonstrates

- Running production services on Linux: systemd/Docker, firewalld, volumes,
  retention and disk sizing, backup and upgrade procedure
- SNMP at the OID level — MIB structure, table indexes, why the HC counters
  exist, and the difference between IF-MIB and vendor MIBs
- PromQL: rate over counters, vector matching, recording rules, alert expressions
- Alert design as an operational discipline, not a feature checkbox
- Configuration as code: dashboards, datasources, and targets all provisioned
  from git rather than clicked into a UI and lost on the next container rebuild

## Honest scope note

The compose file, configs, dashboards, and rules are complete and syntactically
valid (`promtool check config` / `check rules` are wired into
`scripts/verify_stack.sh`). The PromQL and dashboards were written against the
metric and label names that `snmp_exporter`'s `if_mib` module produces.

What has **not** been done here is a run against live Cisco hardware with real
SNMP traffic. Thresholds like 45C inlet and 80% uplink utilization are reasonable
starting points, not tuned values — tune them against your own baseline before
trusting them, because an alert threshold nobody has calibrated is a guess with a
pager attached.

When you do run it, record the results in `docs/RUNBOOK.md` under "Verified on",
including the platforms and software versions. Say what you measured; don't imply
more than you did.
