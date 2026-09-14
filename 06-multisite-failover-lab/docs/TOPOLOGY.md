# Topology and Addressing

Two sites, three transit connections, one inter-site DWDM circuit, one AS.

The point of the design is not BGP for its own sake. It is to make the physical
layer's failure modes visible — which is the connection back to the rest of this
repository. Redundant fiber, diverse paths, and DWDM circuits are expensive, and
they only buy anything if the routing layer notices the failure quickly and
correctly. This lab is where you find out that it often does not.

---

## Diagram

```mermaid
graph TB
    subgraph INET["Internet"]
        ISP1["ISP1<br/>AS 64512<br/>isp1-pe1"]
        ISP2A["ISP2 · POP A<br/>AS 64513<br/>isp2-pe1"]
        ISP2B["ISP2 · POP B<br/>AS 64513<br/>isp2-pe2"]
    end

    subgraph HQ["Site A — PLU-HQ · AS 65001 · primary"]
        HQ1["plu-hq-edge01<br/>Lo0 10.255.0.1"]
        HQ2["plu-hq-edge02<br/>Lo0 10.255.0.2"]
        HQLAN["10.20.0.0/16<br/>NAT to 203.0.113.0/25"]
    end

    subgraph DR["Site B — PLU-DR · AS 65001 · backup"]
        DR1["plu-dr-edge01<br/>Lo0 10.255.0.3"]
        DRLAN["10.30.0.0/16<br/>NAT to 203.0.113.128/25"]
    end

    ISP1 ---|"eBGP · 198.51.100.0/30"| HQ1
    ISP2A ---|"eBGP · 198.51.100.4/30"| HQ2
    ISP2B ---|"eBGP · 198.51.100.8/30"| DR1

    HQ1 ---|"iBGP + OSPF<br/>10.255.1.4/30"| HQ2
    HQ1 ===|"DWDM 10G wave<br/>iBGP + OSPF · 10.255.1.0/30"| DR1

    HQ1 --- HQLAN
    HQ2 --- HQLAN
    DR1 --- DRLAN
```

The double line is the long-haul circuit. Everything interesting in this lab
happens to it.

---

## Addressing

### Loopbacks — the iBGP and OSPF router IDs

| Device | Loopback0 |
|---|---|
| plu-hq-edge01 | 10.255.0.1/32 |
| plu-hq-edge02 | 10.255.0.2/32 |
| plu-dr-edge01 | 10.255.0.3/32 |

iBGP peers on loopbacks so a session survives the loss of any one physical path
between two routers. eBGP peers on the directly connected interface, because
there is only one path and pretending otherwise delays failure detection.

### Point-to-point links

| Link | Subnet | A end | B end |
|---|---|---|---|
| plu-hq-edge01 ↔ isp1-pe1 | 198.51.100.0/30 | .1 (HQ) | .2 (ISP1) |
| plu-hq-edge02 ↔ isp2-pe1 | 198.51.100.4/30 | .5 (HQ) | .6 (ISP2) |
| plu-dr-edge01 ↔ isp2-pe2 | 198.51.100.8/30 | .9 (DR) | .10 (ISP2) |
| plu-hq-edge01 ↔ plu-dr-edge01 (DWDM) | 10.255.1.0/30 | .1 (HQ) | .2 (DR) |
| plu-hq-edge01 ↔ plu-hq-edge02 | 10.255.1.4/30 | .5 | .6 |

### Public space

| Prefix | Use |
|---|---|
| 203.0.113.0/24 | The aggregate. Announced from both sites. |
| 203.0.113.0/25 | HQ NAT pool (not announced separately) |
| 203.0.113.128/25 | DR NAT pool (not announced separately) |

**Only the /24 is announced.** Announcing the two /25s would give the internet a
more-specific route to each site and defeat the whole design: traffic would
follow longest-match to the site that owns the /25 regardless of which site is
healthy, and the backup path would never be used. This is the single most common
way a dual-site BGP design is built wrong, and it looks fine until the day it
matters.

### Internal

| Prefix | Site |
|---|---|
| 10.20.0.0/16 | PLU-HQ — the same space as projects 01–04 |
| 10.30.0.0/16 | PLU-DR |
| 10.255.0.0/24 | Loopbacks |
| 10.255.1.0/24 | Internal point-to-point links |

---

## AS numbers

| ASN | Who | Notes |
|---|---|---|
| 65001 | PLU | Private ASN. A real deployment needs an assigned ASN and address space. |
| 64512 | ISP1 | Lab only |
| 64513 | ISP2 | Lab only — both POPs, so the DR path re-enters the *same* AS |

**ISP2 serving both HQ and DR is deliberate**, and it is the flaw the lab is
built to expose. It looks like redundancy on a diagram: two circuits, two POPs,
two physical paths. It is one commercial relationship, one backbone, and one
routing policy. Test case F6 kills ISP2 entirely and shows the DR site does not
help.

Real diversity means diverse *providers*, diverse *physical paths*, and diverse
*failure domains*. Two circuits from the same carrier down the same conduit are
one circuit with two invoices — and both of those words are checkable at
procurement time, before the money is spent.

---

## Routing policy

### Outbound — which way our traffic leaves

| Path | Local preference | Meaning |
|---|---|---|
| ISP1 via plu-hq-edge01 | 200 | Primary |
| ISP2 via plu-hq-edge02 | 150 | Secondary, same site |
| ISP2 via plu-dr-edge01 | 100 (default) | Last resort |

Local preference is the first tiebreaker in the BGP decision process after weight,
and it is propagated across iBGP — which makes it the right knob for "the whole
AS should prefer this exit".

### Inbound — which way traffic reaches us

Harder, because you are asking other people's routers to make a choice.

| Site | Announcement | Mechanism |
|---|---|---|
| HQ | 203.0.113.0/24, no prepend | Preferred by shortest AS path |
| DR | 203.0.113.0/24, AS path prepended 3× | Made deliberately less attractive |
| DR | Also tagged with ISP2's "set local-pref 80" community | Belt and braces |

Two mechanisms because neither is reliable alone. AS-path prepending is only a
*hint* — a network several hops away with its own local-pref policy will ignore
your prepends entirely, since local preference is evaluated before AS path
length. The community is honoured directly by ISP2 and is much stronger, but only
works with one provider and only if they publish and honour the community.

**You do not control inbound path selection. You influence it.** Anyone who tells
you otherwise has not watched traffic arrive on the backup circuit for a week
while everything looked correct locally.

---

## Convergence design

| Mechanism | Setting | Detects | Time |
|---|---|---|---|
| Physical link down + `fast-external-fallover` | default on | Interface goes down | < 1 s |
| BFD | 300 ms × 3 | Forwarding failure with the link still up | ~900 ms |
| BGP hold timer | 9 s (keepalive 3 s) | Peer stops answering | 9 s |
| BGP default hold timer | 180 s | — | up to 3 minutes |

**BFD is the whole point of this lab.**

A DWDM circuit fails in a way that a plain Ethernet link does not: the transport
breaks somewhere in the middle, and the transponder keeps the *client-side*
interface up at both ends. The router sees a live link with a working PHY. From
its point of view, nothing has happened.

Without BFD, you wait for the BGP hold timer. At the default 180 seconds, that is
three minutes of traffic forwarded into a circuit that goes nowhere — a black
hole, which is worse than an outage because monitoring shows the link up and the
protocol adjacency established until the moment it does not.

With BFD at 300 ms × 3, the session drops in under a second and the backup path
takes over before most TCP sessions time out.

This is why the physical-layer work in projects 04 and 05 matters. Redundancy you
paid for that the routing layer does not notice for three minutes is redundancy
you did not buy.
