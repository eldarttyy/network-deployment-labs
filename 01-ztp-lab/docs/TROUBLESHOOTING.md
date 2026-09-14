# ZTP Troubleshooting

Ordered by how often each one actually happens. The method is always the same: find out how
far down the chain the device got, then debug only that link.

```
[1] link up  ->  [2] DHCP lease  ->  [3] bootfile fetch  ->  [4] config fetch  ->  [5] apply
```

Determine the stage first:

```bash
# Stage 1-2: did we even see a DISCOVER?
sudo journalctl -u dnsmasq --since "10 min ago" | grep -i "$MAC"

# Stage 3: did the bootstrap file go out?
sudo journalctl -u dnsmasq --since "10 min ago" | grep -i tftp

# Stage 4-5: did the device call home?
sudo grep "$SERIAL" /var/log/nginx/ztp-status.log
```

---

## Symptom: no DHCPDISCOVER ever appears

The device is not reaching the server at layer 1/2.

```bash
# Is anything at all arriving on the provisioning interface?
sudo tcpdump -ni eth1 -e -vv port 67 or port 68
```

| Cause | Check | Fix |
|---|---|---|
| Wrong physical port | Link LED, `ip -s link show eth1` for RX counters | Re-cable |
| Port in wrong VLAN | Switch: `show interface status` for the port | Move to provisioning VLAN |
| Device booted from an existing startup-config | Console: does it have a hostname already? | `write erase` + `delete vlan.dat` + `reload` |
| Device management port defaults to a different interface | Platform docs — some models ZTP on the front-panel ports, not the OOB port | Cable the interface the platform actually uses |
| Server firewall dropping | `sudo firewall-cmd --list-all` / `sudo ufw status` | Re-run `setup_server.sh`, or add the interface to the trusted zone |

If tcpdump shows the DISCOVER but dnsmasq's log does not, dnsmasq is bound to the wrong
interface. Check `interface=` in `/etc/dnsmasq.d/ztp.conf` and confirm with `ss -ulnp | grep :67`.

---

## Symptom: DHCPOFFER sent, but device never REQUESTs

Classic sign of a **second DHCP server** on the segment. The device took the other lease.

```bash
sudo nmap --script broadcast-dhcp-discover -e eth1
# More than one "Server Identifier" = you have a problem
```

Also check whether your own scope is exhausted:
```bash
# dnsmasq
sudo grep -c . /var/lib/misc/dnsmasq.leases
# ISC
sudo grep -c "^lease" /var/lib/dhcpd/dhcpd.leases
```

---

## Symptom: device gets an IP, then sits idle forever

It has a lease but no bootfile. Option 67 is missing or the device does not read the option
you set.

```bash
# What did we actually send? Read it off the wire, not off the config file.
sudo tcpdump -ni eth1 -vv -s0 port 67 or port 68 | grep -A30 "DHCP-Message.*ACK"
```

Look for:
- `BF Option 67, length N: "ztp_bootstrap.py"` — the bootfile
- `TS Option 66` and/or `Option 150` — where to get it from
- Non-empty `siaddr` in the BOOTP header — some bootloaders use *only* this

Set option 66, option 150, **and** `next-server`/`siaddr`. They cost nothing and different
platforms read different ones. Cisco IOS prefers 150; Arista reads 66; a few older loaders
ignore both and use siaddr.

Also check the vendor class actually matches:
```bash
sudo journalctl -u dnsmasq | grep -i "vendor class"
```
If your `dhcp-vendorclass` match string is wrong, the tagged options silently do not apply
and the device gets only the untagged defaults.

---

## Symptom: TFTP request arrives but transfer fails

The number one cause on RHEL-family hosts is **SELinux**, and it is silent — the client just
gets "file not found."

```bash
# Is SELinux the problem?
sudo ausearch -m avc -ts recent | grep tftp

# Correct labels look like: system_u:object_r:tftpdir_rw_t:s0
ls -Z /srv/tftpboot/

# Fix
sudo semanage fcontext -a -t tftpdir_rw_t "/srv/tftpboot(/.*)?"
sudo restorecon -Rv /srv/tftpboot
```

Second cause: **permissions**. tftpd drops privileges to `nobody`.
```bash
sudo find /srv/tftpboot ! -perm -o=r        # anything listed here is unreadable to tftpd
sudo chmod -R a+rX /srv/tftpboot
```

Third cause: **path**. `tftp-root=/srv/tftpboot` plus a client request for `configs/X.cfg`
means the file must be at `/srv/tftpboot/configs/X.cfg`. With `tftp-secure` enabled, `../`
escapes are refused (correctly).

Fourth cause: **blocksize negotiation**. Some switch bootloaders negotiate a blocksize the
server accepts but the loader then mishandles, producing truncated files. `tftp-no-blocksize`
in the dnsmasq config forces the safe 512-byte default.

Test the exact path the device will use:
```bash
tftp 192.168.100.10 -c get configs/FOC2447L0AB.cfg /tmp/test.cfg && wc -c /tmp/test.cfg
```

---

## Symptom: bootstrap runs, reports `fetch_failed`

The device ran the script but could not get its config.

```bash
grep "state=fetch_failed" /var/log/nginx/ztp-status.log
grep " 404 " /var/log/nginx/ztp-access.log
```

Almost always a **serial mismatch**: the file is named for the serial in your CSV, and the
device reports a different one.

```bash
# What did it ask for?
grep "GET /configs/" /var/log/nginx/ztp-access.log | tail
# What do we have?
ls /srv/tftpboot/configs/
```

Common divergences:
- Case. `render_configs.py` uppercases serials; `ztp_bootstrap.py` uppercases what it reads.
  If you renamed files by hand, you may have broken this.
- Leading/trailing whitespace in the CSV.
- Chassis serial vs. motherboard/processor-board serial. `show version` prints both on some
  platforms; ZTP typically reports the **system serial number**. The script tries that first
  and falls back to the processor board ID.
- Stack members. A stack reports the *active* member's serial. Inventory the stack by its
  active unit, and re-verify after any stack master change.

---

## Symptom: config applied, but device is unreachable afterward

The config was bad, and it was applied and saved. Recovery requires console.

Preventable causes, all worth checking before the batch:
- Management VLAN in the config is not the VLAN the mgmt port is actually in.
- `ip default-gateway` pointing at an address not on the mgmt subnet.
- ACL applied to VTY that excludes your jump host.
- Uplink `switchport trunk allowed vlan` list missing the mgmt VLAN, so the SVI is up but
  isolated.

This is exactly what the single-device pilot in Phase 2.5 of the runbook exists to catch.

---

## Symptom: works for one device, fails when the batch powers on together

Concurrency. TFTP daemons cap simultaneous transfers, and 48 switches booting at once will
blow past it.

- Stagger power-on in groups of ~10.
- Prefer HTTP over TFTP for the config fetch — nginx handles the concurrency without effort.
  `ztp_bootstrap.py` already tries HTTP first for this reason.
- Watch for `dnsmasq-tftp: failed sending ... no more transfer slots` in the journal.

---

## Useful one-liners

```bash
# Live DHCP + TFTP feed, filtered to one device
sudo journalctl -fu dnsmasq | grep --line-buffered -i '00:1a:2b:3c:4d:01'

# Current leases
cat /var/lib/misc/dnsmasq.leases                     # dnsmasq
sudo grep -A5 "^lease" /var/lib/dhcpd/dhcpd.leases   # ISC

# Every serial that completed, deduplicated
grep -oP 'serial=\K[A-Z0-9]+(?=&state=complete)' /var/log/nginx/ztp-status.log | sort -u

# Devices that started but never completed
comm -23 \
  <(grep -oP 'serial=\K[A-Z0-9]+(?=&state=started)'  /var/log/nginx/ztp-status.log | sort -u) \
  <(grep -oP 'serial=\K[A-Z0-9]+(?=&state=complete)' /var/log/nginx/ztp-status.log | sort -u)

# Decode a full DHCP exchange
sudo tcpdump -ni eth1 -vvv -s0 -c 20 'port 67 or port 68'

# Confirm what the config template rendered to, without deploying
python3 scripts/render_configs.py --inventory inventory.csv \
    --template tftpboot/configs/access-switch.tmpl --outdir /tmp/preview && \
    less /tmp/preview/FOC2447L0AB.cfg
```
