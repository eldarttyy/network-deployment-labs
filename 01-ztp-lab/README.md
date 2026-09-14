# 01 — Zero-Touch Provisioning (ZTP) Lab

Auto-provision switch configurations at first boot using a Linux server running DHCP + TFTP/HTTP.
Rack the switch, plug in the management port, power on, walk away. It comes up with the right
hostname, VLANs, uplinks, SNMP, and AAA — no console cable, no per-device typing.

## Why this project

This is the closest single project to what a deployment technician actually does at scale.
Nobody consoles into 400 switches. They stage a provisioning server, verify the DHCP scope,
and let the fleet build itself. This lab proves you understand the whole chain:

```
switch boots -> DHCP DISCOVER -> server offers IP + option 67 (bootfile) + option 150 (TFTP)
             -> switch TFTPs the bootstrap script -> script identifies itself by serial
             -> downloads its own config -> applies -> saves -> reloads clean
```

## What's here

| Path | Purpose |
|---|---|
| `dhcp/dnsmasq.conf` | Single-daemon DHCP+TFTP setup (fastest lab path) |
| `dhcp/dhcpd.conf` | ISC DHCP equivalent — closer to what production actually runs |
| `scripts/setup_server.sh` | Installs and configures the provisioning server on RHEL/Fedora or Debian/Ubuntu |
| `scripts/render_configs.py` | Renders per-device configs from `inventory.csv` + a template. Pure stdlib. |
| `scripts/verify_ztp.sh` | Preflight: is DHCP listening, is TFTP serving, are configs readable, is the firewall open |
| `tftpboot/ztp_bootstrap.py` | Runs *on the switch* (IOS-XE guestshell / Arista ZTP). Identifies device, pulls its config. |
| `tftpboot/configs/access-switch.tmpl` | The golden config template |
| `inventory.csv` | Serial -> hostname/mgmt IP/VLAN mapping |
| `docs/RUNBOOK.md` | Step-by-step deployment procedure |
| `docs/TROUBLESHOOTING.md` | The failure modes you will actually hit, and the packet-level way to find them |

## Quick start

```bash
# 1. Render configs from inventory
python3 scripts/render_configs.py \
    --inventory inventory.csv \
    --template tftpboot/configs/access-switch.tmpl \
    --outdir tftpboot/configs

# 2. Stand up the server (needs root)
sudo ./scripts/setup_server.sh --interface eth1 --mode dnsmasq

# 3. Preflight
./scripts/verify_ztp.sh 192.168.100.10

# 4. Rack, cable mgmt port to the provisioning VLAN, power on.
# 5. Watch it happen
sudo journalctl -fu dnsmasq
```

## Lab topology

```
                 +---------------------------+
                 |  Linux provisioning host  |
                 |  192.168.100.10/24        |
                 |  dnsmasq: DHCP + TFTP     |
                 |  nginx:   HTTP (images)   |
                 +-------------+-------------+
                               | eth1 (access VLAN 100 "PROVISION")
                    +----------+----------+
                    |   Lab access switch  |
                    +----+------------+----+
                         |            |
                  new switch #1  new switch #2
                  (factory default, no config)
```

## Skills this demonstrates

- Linux service administration (dnsmasq / isc-dhcp-server / tftp-server, systemd, firewalld)
- DHCP option-level understanding (60, 66, 67, 150) — not just "I set up DHCP"
- TFTP/HTTP file serving and permission/SELinux debugging
- Config templating and inventory-driven deployment
- Repeatable, documented provisioning process for at-scale hardware installs

## Honest scope note

The bootstrap script targets Cisco IOS-XE (guestshell Python) and Arista EOS ZTP, which are the
two most common ZTP implementations. It has been written against the documented behavior of both.
If you run this against real hardware, record the actual model, software version, and any deviations
in `docs/RUNBOOK.md` under "Verified on" — an unverified claim is worse than no claim in an interview.
