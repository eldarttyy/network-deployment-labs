# Building the Lab

Six routers, four links you can break. Three ways to build it, in order of how
faithful the failure modes are.

---

## Option A — GNS3 or EVE-NG with IOSv / CSR1000v

The configs in `configs/` are written for this. Closest to real hardware, and the
only option where the `show` output matches what you would type on a real box.

**Images:** you need your own. IOSv and CSR1000v require a Cisco licence
(available through a Cisco Learning Network subscription or DevNet). Nothing in
this repo redistributes an image, and neither should you.

**Resources:** 6 × IOSv ≈ 3 GB RAM, or 6 × CSR1000v ≈ 15 GB. Start with IOSv.

**Topology to draw:**

| From | Interface | To | Interface |
|---|---|---|---|
| plu-hq-edge01 | Gi0/0 | isp1-pe1 | Gi0/0 |
| plu-hq-edge01 | Gi0/1 | plu-dr-edge01 | Gi0/1 |
| plu-hq-edge01 | Gi0/2 | plu-hq-edge02 | Gi0/2 |
| plu-hq-edge02 | Gi0/0 | isp2-pe1 | Gi0/0 |
| plu-dr-edge01 | Gi0/0 | isp2-pe2 | Gi0/0 |
| isp2-pe1 | Gi0/1 | isp2-pe2 | Gi0/1 |

**Loading configs:** paste them into each device's console, or in GNS3 drop the
`.cfg` into the node's `configs/` directory before first boot. Replace every
`REPLACE_ME` first — the design tests will fail the build if a real credential
ends up in a file, but they cannot stop you pasting one into a console.

**Important for test F4:** insert a GNS3 *switch* between `plu-hq-edge01 Gi0/1`
and `plu-dr-edge01 Gi0/1`. That is what lets you shut one side while the other
side's interface stays up — the silent transport failure. Without the switch in
the middle you can only test the easy case.

---

## Option B — containerlab with FRR or Arista cEOS

Faster to start, trivially scriptable, and the failure injection is better
because you have a Linux namespace to work with.

```yaml
# topology.clab.yml
name: plu-failover

topology:
  nodes:
    hq-edge01: {kind: linux, image: frrouting/frr:v9.1.0}
    hq-edge02: {kind: linux, image: frrouting/frr:v9.1.0}
    dr-edge01: {kind: linux, image: frrouting/frr:v9.1.0}
    isp1-pe1:  {kind: linux, image: frrouting/frr:v9.1.0}
    isp2-pe1:  {kind: linux, image: frrouting/frr:v9.1.0}
    isp2-pe2:  {kind: linux, image: frrouting/frr:v9.1.0}

  links:
    - endpoints: ["hq-edge01:eth1", "isp1-pe1:eth1"]
    - endpoints: ["hq-edge01:eth2", "dr-edge01:eth2"]
    - endpoints: ["hq-edge01:eth3", "hq-edge02:eth3"]
    - endpoints: ["hq-edge02:eth1", "isp2-pe1:eth1"]
    - endpoints: ["dr-edge01:eth1", "isp2-pe2:eth1"]
    - endpoints: ["isp2-pe1:eth2", "isp2-pe2:eth2"]
```

```bash
sudo containerlab deploy -t topology.clab.yml
```

The IOS configs need translating to FRR (`vtysh`) syntax. The design is
identical; the syntax is not. Doing the translation by hand is genuinely useful —
it forces you to understand what each line does rather than what it looks like.

**The advantage:** silent-failure injection is one command.

```bash
# F4: the link stays up, nothing gets through
sudo ip netns exec clab-plu-failover-hq-edge01 \
    tc qdisc add dev eth2 root netem loss 100%

# and back
sudo ip netns exec clab-plu-failover-hq-edge01 tc qdisc del dev eth2 root
```

That is much closer to what a DWDM span failure looks like than shutting an
interface, and it is a one-liner.

---

## Option C — real hardware

Three routers with two Ethernet ports each will do it. Used ISR 1900/2900 or
ASR920s are cheap. A pair of managed switches with VLANs simulates the transit
network.

**What real hardware adds that no emulator does:** timing. Optics that take
50 ms to declare loss of light, a supervisor that takes 400 ms to notice, a CEF
table that lags the RIB. Convergence numbers from an emulator are optimistic and
the difference is not small.

If you have the gear, run at least F1, F2, and F4 on it and record both numbers.

---

## Verifying before you break anything

Establish that the design works before testing what happens when it does not.

```bash
# every session up, and the right number of prefixes
show bgp ipv4 unicast summary

# our aggregate present from the right places, with the right local-pref
show bgp ipv4 unicast 203.0.113.0/24
show bgp ipv4 unicast 0.0.0.0/0

# BFD sessions actually up — "configured" and "up" are different states,
# and a BFD session that never came up is a very quiet failure
show bfd neighbors details

# OSPF adjacencies
show ip ospf neighbor

# reachability from each site
ping 192.0.2.1 source Loopback0
```

**Expected steady state:**

| Check | Expected |
|---|---|
| BGP sessions on plu-hq-edge01 | 3 (ISP1 + 2 iBGP), all Established |
| BGP sessions on plu-hq-edge02 | 3 (ISP2 + 2 iBGP), all Established |
| BGP sessions on plu-dr-edge01 | 3 (ISP2 + 2 iBGP), all Established |
| BFD sessions | up on every eBGP peer and every internal link |
| Default route on all three | next hop toward ISP1 via plu-hq-edge01 (local-pref 200) |
| 203.0.113.0/24 at isp1-pe1 | AS path `65001`, no prepend |
| 203.0.113.0/24 at isp2-pe2 | AS path `65001 65001 65001 65001`, local-pref 80 |

That last row is the one to check carefully. If the DR announcement arrives at
ISP2 without the prepend or without the community, the backup site can win
inbound path selection — and you will not find out until traffic is arriving at
the DR site for no apparent reason, which looks like everything and nothing.

---

## Before you build: run the offline tests

```bash
python3 -m unittest discover -s tests -q
```

27 tests over the configs. They catch missing BFD, an incomplete iBGP mesh, a
missing outbound filter, addressing that disagrees with `docs/TOPOLOGY.md`, and a
credential accidentally committed.

None of it proves the design converges — only the lab does that. But every one of
those mistakes is invisible until a failover, which is exactly when you do not
want to be finding them.
