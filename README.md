# network-deployment-labs

Lab work on the deployment side of network engineering — provisioning, automation,
monitoring, physical-layer documentation and failover design. Every lab that has
tests runs them offline with no hardware attached.

| Lab | What it is | Tests |
|---|---|---|
| [01-ztp-lab](01-ztp-lab/) | Zero-touch provisioning: DHCP options 67/150, TFTP, golden config templates | — |
| [02-network-automation](02-network-automation/) | Python + Ansible config collection, audit and push with rollback | 28 |
| [03-monitoring-stack](03-monitoring-stack/) | Prometheus / Grafana / Alertmanager / snmp_exporter under Docker Compose | — |
| [04-cabling-documentation](04-cabling-documentation/) | Structured cabling records (TIA-606-C identifiers), redlines, record validator | — |
| [05-fiber-otdr-log](05-fiber-otdr-log/) | Fiber loss-budget calculator (TIA-568.3-D / IEEE 802.3) and OTDR notes | 20 |
| [06-multisite-failover-lab](06-multisite-failover-lab/) | Two-site BGP + BFD failover over three transit circuits and a DWDM long-haul | 27 |
| [07-poe-power-budget](07-poe-power-budget/) | PoE budget calculator per 802.3af/at/bt class | 25 |
| [08-ticket-triage](08-ticket-triage/) | Rules-engine ticket triage | 36 |
| [09-remote-hands-runbook](09-remote-hands-runbook/) | Colocation remote-hands SOP | — |

```bash
for d in 02-network-automation 05-fiber-otdr-log 06-multisite-failover-lab 07-poe-power-budget 08-ticket-triage; do
  (cd $d && python3 -m unittest discover -s tests -q)
done
```

Hostnames, addresses and credentials in the configs are lab placeholders
(RFC 5737 / `REPLACE_ME`); nothing here is a production configuration.
