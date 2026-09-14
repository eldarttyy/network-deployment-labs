# ZTP Deployment Runbook

Procedure for provisioning a batch of access switches with zero console interaction.

**Verified on:** _(fill in after your first real run — model, software version, date. Leave blank rather than guessing.)_

| Field | Value |
|---|---|
| Platform / model | |
| Software version | |
| Date of run | |
| Devices provisioned | |
| Success rate | |
| Deviations from this doc | |

---

## Phase 1 — Before deployment day (T-7 days)

### 1.1 Collect serials
Serial numbers come from the packing slip, the shipping manifest, or a barcode scan of the
chassis label. Scan them; do not transcribe by hand. A single mistyped serial is a switch
that boots to factory default and a tech standing in a data closet with no console cable.

Record into `inventory.csv`. One row per device. Required columns: `serial`, `mac`,
`hostname`, `mgmt_ip`.

### 1.2 Validate the inventory
```bash
python3 scripts/render_configs.py --inventory inventory.csv \
    --template tftpboot/configs/access-switch.tmpl \
    --outdir /tmp/ztp-preview --dry-run
```
The renderer hard-fails on duplicate serials and duplicate management IPs. A duplicate
management IP takes **both** switches offline and is the single most expensive inventory
error, which is why it is a fatal error rather than a warning.

### 1.3 Render real configs with real secrets
```bash
export ZTP_TACACS_KEY="$(pass show netops/tacacs-key)"
export ZTP_SNMP_RO="$(pass show netops/snmp-ro)"
export ZTP_BREAKGLASS_HASH="$(pass show netops/breakglass-scrypt)"
export ZTP_ENABLE_HASH="$(pass show netops/enable-scrypt)"

python3 scripts/render_configs.py --inventory inventory.csv \
    --template tftpboot/configs/access-switch.tmpl \
    --outdir tftpboot/configs
```
Secrets come from the environment so they never enter the repo. If you see the
`WARNING: rendered with placeholder secrets` line, the configs are lab-only.

### 1.4 Peer review
Diff one rendered config against the previous deployment's equivalent. Have a second person
read it. Ten minutes here versus a change window at 2am.

```bash
diff -u previous/plu-idf1-sw01.cfg tftpboot/configs/FOC2447L0AB.cfg
```

---

## Phase 2 — Stage the provisioning server (T-1 day)

### 2.1 Isolate the provisioning VLAN
**This is the step people skip and regret.** The provisioning host runs a DHCP server. If it
can reach the production network, it will hand leases to production clients.

Requirements:
- Provisioning VLAN is not trunked to any uplink that reaches production.
- The switch port feeding the provisioning host is an access port in that VLAN only.
- Confirm with `nmap --script broadcast-dhcp-discover -e eth1` — expect zero responses
  before you start your own service.

### 2.2 Build the server
```bash
sudo ./scripts/setup_server.sh --interface eth1 --mode dnsmasq
```

### 2.3 Generate DHCP reservations
```bash
python3 scripts/render_configs.py --inventory inventory.csv \
    --emit-reservations dnsmasq | sudo tee /etc/dnsmasq.d/reservations.conf
sudo systemctl restart dnsmasq
```
Reservations pin the management IP to the MAC, so a reprovision returns the device to the
same address and your monitoring/documentation stays accurate.

### 2.4 Preflight
```bash
./scripts/verify_ztp.sh 192.168.100.10
```
Do not proceed with any FAIL. WARNs are judgement calls — read each one.

### 2.5 Single-device pilot
Provision **one** switch end to end before touching the rest of the batch. Confirm:
- [ ] It got the expected management IP
- [ ] Hostname is correct
- [ ] `show running-config` matches the rendered file
- [ ] SSH works with TACACS credentials
- [ ] Break-glass local account works (test it now, not during an outage)
- [ ] It appears in the monitoring stack (project 03)
- [ ] Uplink port-channel is up and passing traffic

Only after all seven pass do you proceed to the batch.

---

## Phase 3 — Deployment day

### 3.1 Open the observation windows
Three terminals on the provisioning host:

```bash
# 1 — DHCP transactions
sudo journalctl -fu dnsmasq

# 2 — HTTP config fetches and status pings
sudo tail -f /var/log/nginx/ztp-access.log /var/log/nginx/ztp-status.log

# 3 — packet level, for when the logs are not enough
sudo tcpdump -ni eth1 -vv 'port 67 or port 68 or port 69'
```

### 3.2 Rack and cable
Per device:
1. Rack and secure (see project 10 for the physical build standard).
2. Cable the management/uplink port into the provisioning VLAN.
3. Label the port and the cable at both ends before energizing (project 04 standard).
4. Power on.

Stagger power-on in groups of ~10. A simultaneous 48-device boot storm will exhaust the TFTP
daemon's concurrent transfer slots and you will spend the afternoon debugging phantom
timeouts that are really just contention.

### 3.3 Expected log sequence per device
```
dnsmasq-dhcp: DHCPDISCOVER(eth1) 00:1a:2b:3c:4d:01
dnsmasq-dhcp: DHCPOFFER(eth1) 192.168.100.101 00:1a:2b:3c:4d:01
dnsmasq-dhcp: DHCPREQUEST(eth1) 192.168.100.101 00:1a:2b:3c:4d:01
dnsmasq-dhcp: DHCPACK(eth1) 192.168.100.101 00:1a:2b:3c:4d:01 plu-idf1-sw01
dnsmasq-tftp: sent /srv/tftpboot/ztp_bootstrap.py to 192.168.100.101
nginx: 192.168.100.101 "GET /ztp/status?serial=FOC2447L0AB&state=started" 204
nginx: 192.168.100.101 "GET /configs/FOC2447L0AB.cfg" 200 8214
nginx: 192.168.100.101 "GET /ztp/status?serial=FOC2447L0AB&state=complete" 204
```
Typical wall-clock time from power-on to `state=complete`: 4–8 minutes, dominated by the
platform's own boot time, not by the transfer.

### 3.4 Track progress
```bash
grep -oP 'serial=\K[A-Z0-9]+(?=&state=complete)' /var/log/nginx/ztp-status.log \
  | sort -u > /tmp/done.txt
cut -d, -f1 inventory.csv | tail -n +2 | sort > /tmp/expected.txt
comm -13 /tmp/done.txt /tmp/expected.txt   # devices not yet complete
```

---

## Phase 4 — Verification and handoff

### 4.1 Automated verification
Use project 02's compliance checker against the new devices:
```bash
cd ../02-network-automation
python3 scripts/compliance_check.py --inventory inventory/lab.yaml --group new_deployment
```

### 4.2 Per-device sign-off
| Serial | Hostname | Mgmt IP reachable | Config matches | SSH/TACACS | In monitoring | Ports labelled | Tech | Date |
|---|---|---|---|---|---|---|---|---|
| | | ☐ | ☐ | ☐ | ☐ | ☐ | | |

### 4.3 Update the record of truth
- [ ] IPAM updated with assigned management addresses
- [ ] Cable/port documentation updated (project 04)
- [ ] Monitoring targets added (project 03)
- [ ] Rack elevation updated (project 10)
- [ ] Deployment ticket closed with serials, photos, and this signed checklist attached

### 4.4 Tear down the provisioning VLAN
When the batch is done, **stop the DHCP server**. A forgotten provisioning host is a rogue
DHCP server waiting for someone to re-trunk that VLAN.

```bash
sudo systemctl stop dnsmasq && sudo systemctl disable dnsmasq
```

---

## Rollback

A device that fails ZTP stays at factory default — reachable by console, and it will retry
ZTP on the next boot. That is the intended failure mode and it is why `ztp_bootstrap.py`
validates the config before applying it.

To force a re-provision of a device that provisioned *incorrectly*:
```
! On the device, from console:
write erase
delete /force vlan.dat
reload
```
Then correct the source of the error in `inventory.csv`, re-render, and power-cycle.
