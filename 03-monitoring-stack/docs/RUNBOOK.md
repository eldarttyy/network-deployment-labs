# Runbook — Deploying the monitoring stack

Target: a clean RHEL/Fedora or Debian/Ubuntu host with Docker. About 45 minutes
from a fresh VM to graphs.

---

## 0. Sizing

| Devices | CPU | RAM | Disk (90d @ 30s) |
|---|---|---|---|
| ≤ 25 switches | 2 vCPU | 4 GB | 20 GB |
| ≤ 100 switches | 4 vCPU | 8 GB | 80 GB |
| ≤ 400 switches | 8 vCPU | 16 GB | 300 GB, and split the SNMP scrape across two exporters |

The number that actually drives disk is **series count**, not device count. A
48-port switch with the modules in this repo produces roughly 700 series. Estimate
`devices × 700 × 2 bytes/sample × samples_per_day × retention_days` and add 40%.

Prometheus does not tolerate a full disk gracefully. Alert on the monitoring
host's own disk (node_exporter is in the compose file for exactly this reason).

---

## 1. Host preparation

```bash
# Fedora / RHEL
sudo dnf install -y docker docker-compose-plugin net-snmp-utils
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"   # log out and back in

# Debian / Ubuntu
sudo apt install -y docker.io docker-compose-v2 snmp
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"
```

`net-snmp-utils` / `snmp` is not optional. When the exporter returns nothing you
need `snmpwalk` to find out whether the problem is the device or the exporter,
and you do not want to be installing tools during an incident.

Firewall — open only what is consumed from elsewhere:

```bash
sudo firewall-cmd --permanent --add-port=3000/tcp   # Grafana
sudo firewall-cmd --permanent --add-port=9090/tcp   # Prometheus (internal only)
sudo firewall-cmd --reload
```

snmp_exporter and blackbox_exporter are bound to `127.0.0.1` in the compose file.
Leave them there. `/snmp?target=` will poll any address you hand it, using the
community in `snmp.yml` — an open exporter is a credentialed SNMP proxy for
anyone who can reach it.

---

## 2. Configure the devices

Every device must permit SNMP from this host. Project 02 already enforces this
in the baseline, so the fastest correct path is to let it do the work:

```bash
cd ../02-network-automation
python3 scripts/compliance_check.py -i inventory/lab.yaml --group access
# then, if the SNMP rules fail:
ansible-playbook ansible/site.yaml --tags snmp --check --diff
ansible-playbook ansible/site.yaml --tags snmp
```

The two lines that matter, and why:

```
snmp-server community <string> RO SNMP_ACL
snmp-server ifindex persist
```

**`ifindex persist` is the one people forget.** Without it, ifIndex values are
reassigned when a switch reloads or a module is inserted. Every graph keeps
drawing — pointed at a different physical port than it was yesterday. There is no
alert for this; it just makes your historical data quietly wrong. Set it before
you start collecting, not after.

---

## 3. Bring the stack up

```bash
cd 03-monitoring-stack
cp .env.example .env
$EDITOR .env                      # set GRAFANA_ADMIN_PASSWORD at minimum

python3 scripts/gen_targets.py    # inventory -> prometheus/targets/*.json
docker compose up -d
./scripts/verify_stack.sh 10.20.10.11
```

`verify_stack.sh` walks the chain in data-flow order, so read its **first**
failure and ignore the rest — everything downstream of a broken link fails too.

---

## 4. First-run verification

Do these in order. Each one rules out a layer.

```bash
# a. can this host reach the device over SNMP at all?
snmpwalk -v2c -c public 10.20.10.11 sysName

# b. does the exporter translate it?
curl -s 'http://localhost:9116/snmp?target=10.20.10.11&module=if_mib&auth=public_v2' | head -40

# c. is Prometheus scraping it?
#    Status -> Targets in the UI, or:
curl -s 'http://localhost:9090/api/v1/targets?state=active' | python3 -m json.tool | grep -A2 health

# d. is there data?
#    Graph tab:  ifOperStatus{device="plu-idf1-sw01"}

# e. does Grafana see it?
#    http://<host>:3000 -> Dashboards -> Network -> Fleet Overview
```

If (a) works and (b) does not, the problem is in `snmp.yml` — nearly always a
metric whose subtree is missing from that module's `walk` list.

---

## 5. Adding a device

Do **not** edit `prometheus/targets/switches.json` by hand.

```bash
# 1. add it to the one real inventory
$EDITOR ../02-network-automation/inventory/lab.yaml

# 2. regenerate and reload
python3 scripts/gen_targets.py --reload
```

The file is regenerated from the inventory, so a hand edit survives exactly until
the next run. Adding devices in one place is the entire point.

---

## 6. Routine operations

```bash
# reload config without dropping the TSDB
curl -X POST http://localhost:9090/-/reload

# validate before reloading — always, on rules especially
docker run --rm -v "$PWD/prometheus:/p:ro" --entrypoint promtool \
    prom/prometheus:v2.53.0 check rules /p/rules/network.rules.yaml

# what is firing right now
curl -s http://localhost:9090/api/v1/alerts | python3 -m json.tool

# silence during planned work (2h, from the Alertmanager UI or:)
amtool --alertmanager.url=http://localhost:9093 silence add \
    device=plu-idf2-sw01 --duration=2h --comment="IDF2 switch replacement, CHG-1042"
```

Silence during maintenance. Do not comment out the rule — a commented rule is a
rule that never comes back, and you will not notice for six months.

### Backup

`prometheus-data` is time-series history: nice to have, not critical, and
expensive to back up. `grafana-data` holds users and API keys. The config is in
git. So:

```bash
docker run --rm -v netmon_grafana-data:/data -v "$PWD":/backup alpine \
    tar czf /backup/grafana-$(date +%F).tar.gz -C /data .
```

For Prometheus history, snapshot rather than copying live files:

```bash
curl -XPOST http://localhost:9090/api/v1/admin/tsdb/snapshot
```

---

## 7. Upgrades

Pin image tags — the compose file does, deliberately. `:latest` on a monitoring
stack means the graphs change on their own schedule.

```bash
$EDITOR docker-compose.yml       # bump one image
docker compose pull prometheus
docker compose up -d prometheus
./scripts/verify_stack.sh
```

One service at a time. Grafana dashboard JSON has schema-version drift between
major releases; if a panel renders empty after an upgrade, that is where to look.

---

## Verified on

Record what you actually ran this against. An unverified claim is worse than no
claim.

| Date | Host OS | Docker | Devices polled | Notes |
|---|---|---|---|---|
| _(fill in)_ | | | | |
