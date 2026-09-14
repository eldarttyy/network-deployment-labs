# Alert response

Every alert in `prometheus/rules/network.rules.yaml` links here by anchor. If you
add an alert without adding a section here, you have added a notification, not an
alert — someone will be woken up at 3am with no idea what to do about it.

**The format is the same every time:** what it means, what it is usually caused
by, what to check in order, and when to escalate.

---

## DeviceDown

**Fires:** SNMP polling has failed for 3 minutes.
**Severity:** critical.

**What it usually is,** in descending order of how often it is actually this:

1. Planned work nobody silenced.
2. Power — a tripped closet breaker, an unplugged PSU, a UPS that failed over
   and then failed.
3. The uplink, not the device. A switch whose only uplink is down is
   indistinguishable from a dead switch, from here.
4. An actual hardware failure. Least common, and the one everyone guesses first.

**Check, in this order:**

```bash
# 1. is it just SNMP, or is it the whole box?
ping 10.20.10.11

# 2. what do its neighbors see? if the neighbor's port to it is down, this is
#    physical; if it is up, the device is alive and the problem is management.
ssh plu-mdf-dist01 'show cdp neighbors detail | include plu-idf1-sw01'
ssh plu-mdf-dist01 'show interface Gi1/0/1 status'

# 3. did anything else in the same closet fail at the same time?
#    one device = device problem. all devices in a closet = power or uplink.
```

In Grafana, the "Reachable devices over time" panel answers step 3 in one glance.
One line stepping down is a device. A cliff is a closet.

**Escalate** when: the whole closet is dark (facilities / power), or the device
is reachable but not forwarding (that is a different, worse problem).

**Before you reload anything**, capture `show logging` — the reload wipes the
buffer, and the buffer is the only record of why it happened.

---

## DeviceSNMPDownButPingable

**Fires:** ICMP succeeds, SNMP fails, for 5 minutes.
**Severity:** warning.

The device is alive. Something specifically about management access broke. This
is nearly always a configuration change, not a failure:

- The SNMP community was changed or removed.
- A management ACL was tightened and this host is not in it.
- The SNMP agent process has wedged (rare, but real on long-uptime boxes).

```bash
snmpwalk -v2c -c public 10.20.10.11 sysName        # confirm from the poller
ssh 10.20.10.11 'show running-config | include snmp-server'
ssh 10.20.10.11 'show snmp'                        # packet counters — is it even receiving?
```

If `show snmp` shows input packets incrementing but no output, it is an ACL. If
it shows nothing arriving, it is routing or a filter upstream.

Run project 02's compliance check against the device — the SNMP rules are in the
policy, so this usually comes back as a one-line finding.

---

## DeviceRebooted

**Fires:** `sysUpTime` under 5 minutes.
**Severity:** warning.

If it was planned, silence it and move on. If it was not:

```bash
ssh 10.20.10.11 'show version | include uptime|reason|restarted'
ssh 10.20.10.11 'show logging | include %SYS-5-RELOAD|%PLATFORM'
dir crashinfo:                    # a crashinfo file means it was not clean
```

**Do this within the hour.** The log buffer is small and wraps; once it is gone,
"why did it reboot" becomes unanswerable, and an unexplained reboot that happens
twice is a hardware RMA you cannot open without evidence.

A switch that reboots and comes back up with a *different* config than expected
is a ZTP misfire — see project 01's troubleshooting doc.

---

## ICMPProbeFailing

**Fires:** no ICMP response for 2 minutes.
**Severity:** critical.

For a gateway, this is an outage. For `public-dns` (1.1.1.1), this means the
site's internet path is down or an upstream is filtering ICMP — check a second
external target before declaring an outage on the strength of one probe.

```bash
traceroute -n 1.1.1.1
ssh plu-mdf-dist01 'show ip route 0.0.0.0'
ssh plu-mdf-dist01 'show ip bgp summary'      # see project 06
```

---

## UplinkDown

**Fires:** an interface whose description starts `UPLINK:` or `TRUNK:` is not up.
**Severity:** critical.

This alert only works because uplink ports are described consistently. That
convention is enforced by project 02's compliance policy, which is a good example
of why documentation standards are an operational control and not paperwork.

**Order of investigation — cheapest and most likely first:**

1. **The far end.** Is the other switch's port up? If both ends are down, the
   problem is between them.
2. **The optic.** `show interface transceiver` — Rx power near or below the
   receiver sensitivity means the light is not arriving.
3. **The fiber.** Reseat, then clean, then swap. In that order. A dirty
   connector is the single most common cause of a fiber link that used to work,
   and cleaning is free. See project 05 for loss budgets and what "too much
   loss" actually means numerically.
4. **The port.** Move to a spare port on both ends to isolate.

```bash
show interface TenGig1/1/1 status
show interface TenGig1/1/1 transceiver detail
show interface TenGig1/1/1 counters errors
show logging | include TenGig1/1/1
```

**Do not** start by replacing the optic. It is the expensive guess, and swapping
parts without measuring is how a 20-minute fix becomes an afternoon.

---

## PortChannelDegraded

**Fires:** at least one member of an uplink bundle is down.
**Severity:** warning — but treat it as urgent.

The site is still up, which is exactly why this gets missed for weeks. It is
running with no redundancy, and the next failure is an outage.

```bash
show etherchannel summary          # look for the flags on each member
show interface Po1                 # aggregate state
show lacp neighbor
```

If a member is in `(s)` suspended state, LACP is not agreeing — usually one end
is configured `on` and the other `active`, or the members have different speeds
or duplex. That is a configuration bug, not a hardware failure, and it will not
resolve on its own.

Follow the same physical-layer order as **UplinkDown** for the failed member.

---

## InterfaceFlapping

**Fires:** more than 3 link transitions in 15 minutes on an uplink or trunk.
**Severity:** warning.

In deployment work this is almost always physical, and almost always fixable
with your hands:

- A patch cord seated just far enough to latch but not far enough to seat. The
  classic. Reseat both ends.
- A dirty fiber connector. Clean with a proper cassette cleaner, not a shirt.
- A bend radius violation somewhere in the run — check project 10's cable
  management notes for what that looks like.
- A marginal optic near the end of its life. The Rx power trend tells you;
  a single reading does not.
- A duplex mismatch on copper (this flaps *and* errors).

```bash
show interface Gi1/0/47 | include error|drop|reset|flap
show interface Gi1/0/47 transceiver detail      # compare Rx to the low warning threshold
show logging | include LINK-3-UPDOWN
```

Fix the physical layer. Do **not** `shutdown`/`no shutdown` and call it resolved
— that clears the symptom and loses the evidence.

---

## InterfaceErrors

**Fires:** sustained error rate above 1 per 10,000 packets for 15 minutes.
**Severity:** warning.

Errors mean frames are arriving damaged. That is a physical-layer problem, and
the type of error narrows it fast:

| Counter | Means |
|---|---|
| CRC / FCS errors | The frame arrived corrupted. Cable, connector, or optic. |
| Runts | Frames under 64 bytes. Usually a duplex mismatch or a bad NIC. |
| Giants | Oversized frames. MTU mismatch across the link. |
| Late collisions | Duplex mismatch, or a cable run over 100 m. Only on copper. |
| Input errors, no CRC | Often the far end, not this port. |

```bash
show interface Gi1/0/12 counters errors
show interface Gi1/0/12 | include duplex|speed
clear counters Gi1/0/12          # then watch — is it accumulating, or historical?
```

**Clear the counters and watch.** A port with 4 million CRC errors from an
incident two years ago is not a current problem, and the raw total cannot tell
you which it is. The rate can, which is why the alert is on the rate.

Copper: reseat, then swap the patch cord, then test the permanent link.
Fiber: clean, then measure. See project 05.

---

## InterfaceDiscards

**Fires:** more than 10 discards/second for 15 minutes.
**Severity:** warning.

Discards without errors are **congestion**, not damage — the frames arrived
intact, and the switch had nowhere to put them. Replacing the cable will not
help. Check utilization on the same interface first; if it is high, this is a
capacity conversation. If utilization is low but discards are high, look for
microbursts (short spikes a 5-minute average hides) or a QoS policy dropping
traffic on purpose.

---

## UplinkSaturated

**Fires:** above 80% of line rate for 30 minutes.
**Severity:** warning.

30 minutes is deliberate. Backups, image pushes, and a lab full of students
starting a download all fill an uplink for ten minutes, and none of those are a
capacity problem.

Sustained saturation on an access-layer uplink means one of:

- Growth. Legitimate; plan the upgrade, and check whether the port channel can
  simply take another member before anyone buys hardware.
- A loop or storm. Check STP topology changes and the broadcast counters. This
  looks like utilization but is a failure.
- One host doing something unusual. `show interface | include rate` on the access
  ports, or check the top talkers if you have flow data.

---

## SwitchCPUHigh

**Fires:** 5-minute CPU average above 80% for 20 minutes.
**Severity:** warning.

An access switch's control plane should be nearly idle. Sustained high CPU means
something is being punted to it:

```bash
show processes cpu sorted | exclude 0.00
show spanning-tree detail | include ieee|occurr|from     # topology change storms
show interface | include broadcast
show platform | include punt                            # platform-dependent
```

`%SYS-1-CPUHOG` or an STP process at the top usually means a topology change loop
— often a device flapping somewhere else in the L2 domain. Fix the flap and the
CPU follows.

---

## SwitchMemoryHigh

**Fires:** a memory pool above 90% for 30 minutes.
**Severity:** warning.

On network gear, steadily climbing memory that never comes back down is a leak,
and the fix is a software upgrade after a TAC case. A high but flat level is
usually just a large table (routes, MAC entries) and is fine. The shape of the
graph over a week matters more than the current value — check it before opening
a case.

---

## PoEBudgetHigh / PoEBudgetCritical

**Fires:** PSE consumption above 85% / 95% of budget.
**Severity:** warning / critical.

The failure mode is not obvious: many platforms do not refuse to power the next
device loudly. They deny power to the lowest-priority port and log it, and
someone finds a dead phone the next morning.

```bash
show power inline
show power inline police
show logging | include ILPOWER
```

Run project 07's calculator against the switch before adding load — it does the
same arithmetic at planning time, when it is still cheap to change the plan.

Options, in order of cost: move devices to another switch, add a second PSU (many
48-port PoE+ switches ship able to power only about half their ports at full
draw on a single supply), or set per-port priority so the important devices win
when the budget is exhausted.

---

## PowerSupplyFailed

**Fires:** a PSU reports anything other than normal or not-present.
**Severity:** critical.

A redundant switch on one supply is one failure from an outage, and there is no
warning for the second one.

```bash
show environment power
show inventory | include PWR
show logging | include PLATFORM_ENV|PWR
```

Confirm it is the supply and not the feed — if both switches in a rack report a
failed supply, check the PDU and the branch circuit before ordering parts. Note
the rack, RU, and PSU slot in the ticket; whoever swaps it will not be you and
"PSU 2" is ambiguous without a location.

---

## TemperatureHigh

**Fires:** inlet temperature above 45C for 15 minutes.
**Severity:** warning.

Check the physical layer before the network:

- Is the closet's cooling running? Weekend and holiday setbacks are a common
  cause, and the graph will show a clean daily sawtooth if that is it.
- Is the intake blocked? Cardboard, cable slack, a stack of spare patch panels.
- Is exhaust being recirculated? Equipment mounted backwards in a rack, or two
  racks pushing hot air into each other's intakes. See project 10.
- Are the fans running? `show environment all`.

Sustained heat does not usually cause an immediate failure. It causes a shortened
lifespan and a mysterious failure eighteen months later.

---

## PrometheusTargetScrapeSlow

**Fires:** a scrape takes over 20 seconds (the timeout is 25).
**Severity:** warning.

The device is close to producing gaps in every graph it feeds. Options:

- Reduce the modules polled for that target.
- Lower `max_repetitions` — counterintuitive, but some older agents handle
  smaller bulk requests far better.
- Give that target its own scrape job with a longer interval.

Rule out CPU on the device first: a switch pegged at 95% CPU responds to SNMP
slowly as a symptom, and fixing the exporter would be treating the wrong end.

---

## NoAlertsEvaluated

**Fires:** any rule evaluation failure in the last 10 minutes.
**Severity:** critical.

Alerting is not trustworthy until this clears — a green dashboard means nothing
if the rules are erroring out. Usually a bad expression pushed without
validation.

```bash
docker logs prometheus 2>&1 | tail -50
docker run --rm -v "$PWD/prometheus:/p:ro" --entrypoint promtool \
    prom/prometheus:v2.53.0 check rules /p/rules/network.rules.yaml
```

Validate rules with `promtool` before reloading. Every time.
