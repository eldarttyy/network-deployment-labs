# 02 — Network Automation with Python + Ansible

SSH into a fleet of switches, pull their configs, audit them against a written policy, and push
standardized changes — with dry-run, diff, verification, and rollback.

## Why this project

"Computer networking" and "Linux" are usually two separate resume claims. This is the project
that fuses them into one provable skill: Python on Linux, driving network devices, with a test
suite that runs in CI.

It is also the answer to the question that follows every deployment: *is the fleet actually
configured the way we think it is?* Past about a dozen devices, nobody can answer that by hand.

## Everything here runs with no lab

`--offline` swaps the SSH backend for a mock that replays canned `show` output from
`mock_devices/`. Same code path, same parsing, same policy engine. It is how the tests run and
how you can demo this in an interview on a laptop with no network.

```bash
python3 -m unittest discover -s tests -q     # 28 tests, no dependencies beyond PyYAML
```

## Quick start

```bash
pip install -r requirements.txt        # only needed for real devices

# --- audit the fleet against the written policy
python3 scripts/compliance_check.py -i inventory/lab.yaml --offline

# --- archive every running-config, secrets redacted, into git
python3 scripts/collect_configs.py -i inventory/lab.yaml --offline \
    --archive ../config-archive --git-commit

# --- see exactly what a change would do, before doing it
python3 scripts/push_config.py -i inventory/lab.yaml \
    --template templates/snmp.j2 --offline

# --- against real gear
export NET_USER=netops NET_PASS='...' NET_ENABLE='...'
python3 scripts/compliance_check.py -i inventory/lab.yaml --group access
```

## What's here

### Python — imperative half

| File | What it does |
|---|---|
| `scripts/netlib.py` | Inventory loading, group-var merging, the connection abstraction (Netmiko / Mock), config normalization, secret redaction |
| `scripts/collect_configs.py` | Parallel config archival with change detection, redaction, and auto-commit to git |
| `scripts/compliance_check.py` | Audits devices against `rules/compliance.yaml`; text/JSON/CSV output; generates a remediation script |
| `scripts/push_config.py` | Templated config push. Dry-run by default, per-device diff, post-change verification, optional rollback |

### Ansible — declarative half

| File | What it does |
|---|---|
| `ansible/site.yaml` | Baseline playbook. `--check --diff` honoured throughout. Backs up before changing, ends cleanly on unreachable hosts. |
| `ansible/roles/baseline/` | Tagged tasks: `ntp`, `logging`, `snmp`, `aaa`, `security`, `stp`, `vlan`, `edge` |

```bash
cd ansible
ansible-playbook site.yaml --check --diff          # dry run
ansible-playbook site.yaml --limit access --tags snmp
ansible-playbook site.yaml --limit plu-idf1-sw01   # pilot one device first
```

### Why both?

They answer different questions, and knowing which to reach for is the actual skill.

**Ansible** is right for the steady-state baseline — declarative, idempotent, "make the fleet
look like this." A second run reports zero changes, which makes "run the playbook" a safe
answer to "is the fleet right?"

**Python** is right for everything Ansible is awkward at: parsing arbitrary `show` output,
custom policy logic, change detection across time, and anything where you need a real diff
before you commit. `compliance_check.py`'s interface-scoped rules would be miserable as a
playbook.

## The safety model

This is the part worth talking about in an interview, because it is what separates automation
from a fleet-wide outage.

1. **Dry-run is the default.** `push_config.py` requires `--apply`. Nothing changes by accident.
2. **Forbidden commands are refused at render time** — `write erase`, `reload`, `format`,
   `no aaa new-model`. Not a security boundary; a guardrail against a bad template plus a tired
   operator at 2am.
3. **Undefined template variables are a hard error**, never a literal `{{var}}` pushed to a device.
4. **Pushes are serial, not parallel.** A parallel push turns a bad template into a site-wide
   outage in four seconds. Serial gives you time to hit Ctrl-C.
5. **Post-change verification** re-reads the running-config and confirms each line landed.
6. **`--rollback-on-fail`** negates the change on any device that fails verification.
7. **Stop-on-first-failure** when applying. Fix the cause, re-run; the changes are idempotent.
8. **Secrets are redacted before archival.** A config archive without `redact()` is a
   credential archive.
9. **Credentials come from the environment**, never the inventory. `inventory/lab.yaml` is safe
   to commit.

## Compliance policy

`rules/compliance.yaml` is a written, reviewable, version-controlled statement of what "correct"
means. Rule types: `must_contain`, `must_not_contain`, and `interface` (per-interface assertions
scoped by a regex, with an exclusion pattern so uplinks are not judged by edge-port rules).

Rules are scoped by group and can reference inventory vars, so `logging host {{syslog_server}}`
checks the right collector per site.

Findings collapse by rule — 24 edge ports missing BPDU guard reports as one finding across
`GigabitEthernet1/0/1-24 (24 ports)`, not 24 lines. A report nobody reads catches nothing.

Sample output against the deliberately broken mock device:

```
  [FAIL]  plu-idf2-sw02 — 158 finding(s)
          CRITICAL AAA is configured  (2)
                   missing: aaa new-model
                   missing: aaa authentication login default
          CRITICAL Telnet is disabled
                   present but forbidden: ^ transport input all
          HIGH     Edge ports have portfast and BPDU guard  (24)
                   missing 'spanning-tree bpduguard enable'  on GigabitEthernet1/0/1-24 (24 ports)
```

Exit code is non-zero when findings reach `--fail-on` severity, so this drops straight into CI
or a cron job.

## How this connects to the other projects

- **Project 01 (ZTP)** provisions the devices; this project verifies they came up correctly.
  `--group new_deployment` is the post-provisioning gate.
- **Project 03 (monitoring)** consumes the SNMP config this project enforces. `snmp-server
  ifindex persist` is in the baseline specifically because without it, ifIndex values shuffle on
  reload and every interface graph silently starts charting a different physical port.
- **Project 04 (cabling documentation)** defines the interface-description format, and the
  "Interface descriptions follow the labeling standard" rule in `rules/compliance.yaml` is what
  makes it enforceable. A naming convention nobody checks is a naming convention nobody follows —
  and project 03's uplink alerting matches on those prefixes, so a sloppy description is not a
  cosmetic problem.
- **Project 07 (PoE budget)** parses the `show power inline` output this tooling collects.

## Adding your own devices

Capture fixtures from real gear so the mock backend mirrors your environment:

```bash
mkdir -p mock_devices/my-switch
python3 scripts/collect_configs.py -i inventory/lab.yaml --pattern my-switch \
    --archive mock_devices/my-switch
mv mock_devices/my-switch/my-switch.cfg mock_devices/my-switch/show_running_config.txt
```

Route the capture through `collect_configs.py` rather than raw SSH so redaction runs.
