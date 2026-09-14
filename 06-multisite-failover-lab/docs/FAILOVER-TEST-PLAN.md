# Failover Test Plan

Nine test cases. Each one states what is being broken, what should happen, how to
measure it, and what it would mean if the result is different.

**Record the results.** `tests/results-template.md` is the form. An untested
failover design is a hypothesis, and the day you find out is the day it matters.

---

## How to measure convergence

Two clocks, and they answer different questions.

```bash
# 1. Data plane — what a user experiences.
#    Count the lost packets, do not eyeball the output.
ping 192.0.2.1 -i 0.2 -c 300 | tail -3

# 2. Control plane — what BGP did, with timestamps.
#    (service timestamps log datetime msec is set on every device for this)
show logging | include BGP|BFD|LINK-3
show bgp ipv4 unicast 0.0.0.0/0
show bgp ipv4 unicast summary
```

Data-plane outage is the number that matters to users. Control-plane
reconvergence is the number that explains it. Report both — "BGP converged in
900 ms" is not much comfort if the data plane took 40 seconds because of a stale
CEF entry.

Ping at 0.2 s intervals: 5 packets per second gives 200 ms resolution, which is
enough to distinguish sub-second failover from "a couple of seconds" without
generating a flood.

---

## F1 — Primary transit link fails (physical)

**Break:** `interface Gi0/0` → `shutdown` on `plu-hq-edge01`, or unplug it.

**Expect:**
- eBGP session to ISP1 drops immediately (`fast-external-fallover`), not after
  the hold timer
- Outbound traffic shifts to ISP2 via `plu-hq-edge02` (local-pref 150)
- Inbound continues to arrive at HQ — `plu-hq-edge02` still announces the /24
  with no prepend
- **Data-plane outage < 2 s**

**Verify:**
```bash
show ip route 0.0.0.0
show bgp ipv4 unicast 0.0.0.0/0        ! next hop should be 198.51.100.6
```

**If it is slower than 2 s:** `fast-external-fallover` is disabled, or the
interface is not really going down (a media converter or a switch between the
router and the handoff will hold the link up — a very common lab-vs-real
difference, and the reason F2 exists).

---

## F2 — Primary transit fails *without* the link going down

**Break:** on `isp1-pe1`, `router bgp 64512` → `neighbor 198.51.100.1 shutdown`.
The interface stays up on both ends; only the session dies. This simulates a
provider-side fault, a filtering mistake, or a device that is up but not
forwarding.

**Expect:**
- Link stays up. `show interface` on `plu-hq-edge01` shows no change at all.
- BFD detects loss of the peer in ~900 ms
- Traffic shifts to ISP2
- **Data-plane outage < 2 s**

**Now do it again with BFD disabled** — `no neighbor 198.51.100.2 fall-over bfd`:

- Detection now takes the hold time: **9 s** with the configured `timers 3 9`,
  or **180 s** at IOS defaults
- Every packet sent during that window is dropped by a provider that is not
  forwarding

**This is the most important test in the plan.** It is the one that justifies
BFD to someone who thinks link-down detection is enough, and it is the failure
mode a physical-layer technician needs to understand: *the link light is not the
service*.

---

## F3 — DWDM inter-site circuit fails

**Break:** `shutdown` on `Gi0/1` of `plu-hq-edge01`.

**Expect:**
- OSPF adjacency to `plu-dr-edge01` drops
- The `10.255.0.1 ↔ 10.255.0.3` iBGP session drops — its loopback route is gone
- **Both sites keep working independently.** HQ exits via ISP1; DR exits via
  ISP2 POP B
- Both sites continue announcing the /24. Inbound still prefers HQ because of
  the DR site's prepend
- **No user-visible outage at either site**

**Verify there is no black hole:**
```bash
! on plu-dr-edge01 — must NOT still be pointing at HQ
show ip route 0.0.0.0
show bgp ipv4 unicast summary
```

**If DR loses internet access:** the DR site was depending on HQ for its default
route rather than using its own eBGP session. That is a design bug, and it is a
common one — it hides completely while the inter-site link is up.

---

## F4 — DWDM circuit fails *silently* (the transponder keeps the port up)

**Break:** the interesting one. In GNS3/EVE-NG, add a switch between the two
routers and shut the port on the far side, so `plu-hq-edge01 Gi0/1` stays up
while nothing gets through. In containerlab, drop the traffic with `tc`:

```bash
# on the host, in the hq-edge01 namespace
tc qdisc add dev eth1 root netem loss 100%
```

**Expect:**
- Interface stays **up/up** at both ends. No link-down. No log message.
- BFD fails in ~900 ms and tears down both the OSPF adjacency and the iBGP
  session
- Same outcome as F3, in under a second

**Without BFD**, this is a black hole: the interface is up, OSPF holds the
adjacency for its dead interval (40 s at defaults), iBGP holds for its hold time,
and traffic is forwarded into a circuit that goes nowhere the entire time.
Monitoring shows the link up and the protocols established — which is *worse*
than an outage, because everything looks fine.

**This is what DWDM and long-haul transport actually fail like.** The transponder
terminates the client-side optics locally; a fault in the middle of the span does
not propagate to the client port unless the transport gear is explicitly
configured to squelch it. Ask your transport provider whether they do. Assume
they do not.

---

## F5 — Primary site total loss

**Break:** power off both `plu-hq-edge01` and `plu-hq-edge02`.

**Expect:**
- Both HQ announcements withdraw
- The DR announcement is now the only path to 203.0.113.0/24, so the prepends
  stop mattering — a longer path beats no path
- Inbound traffic arrives at DR within one BGP propagation cycle
- **Convergence: seconds locally; up to a few minutes globally**, because you
  are now waiting on other people's routers, their MRAI timers, and their route
  dampening

**Verify** from outside the AS: check a public looking glass, or `show bgp` on
the ISP routers.

**The honest number to quote here is the global one.** Local convergence is fast
and mostly irrelevant to a user in another country whose ISP has not yet
re-propagated the change. Site failover is a minutes-scale event, not a
sub-second one, and designing on the assumption that it is sub-second leads to
promises you cannot keep.

---

## F6 — ISP2 fails entirely (both POPs)

**Break:** shut the customer-facing interfaces on both `isp2-pe1` and
`isp2-pe2`.

**Expect:**
- HQ keeps working via ISP1
- **DR loses internet entirely** — its only transit was ISP2
- If HQ were also down at the same time, the whole AS would be offline despite
  "three circuits and two sites"

**This is the design flaw the lab is built to expose.** Three circuits, two
sites, two providers on paper. But the DR site's only path is ISP2, and ISP2's
two POPs share one backbone and one company.

The fix is not more circuits. It is:

- A second, different provider at the DR site
- Diverse physical paths — verified, in writing, with circuit IDs; carriers
  routinely sell "diverse" circuits that share a conduit after an acquisition
- Diverse failure domains: different power, different building entrances,
  different upstream peering

Two circuits from the same carrier down the same conduit is one circuit with two
invoices. That is a procurement question, and it is answerable *before* the money
is spent — which is the best possible time to ask it.

---

## F7 — Route leak (the self-inflicted one)

**Break:** on `plu-hq-edge01`, remove the outbound filter:
`no neighbor 198.51.100.2 route-map ISP1-OUT out`

**Expect:**
- `plu-hq-edge01` now announces everything it knows to ISP1, including routes
  learned from ISP2 — AS 65001 has just advertised itself as transit between two
  providers
- `isp1-pe1`'s `maximum-prefix 10` trips and drops the session
- **Outbound traffic fails over to ISP2**, which looks from the inside like a
  circuit failure

**The lesson:** the provider's inbound filter is what stops your mistake from
becoming an internet-wide incident. Do not rely on it. The
`route-map ISP1-OUT deny 20` at the end of your own policy is the control you own
— an outbound policy that ends in an implicit permit is how a customer becomes a
transit provider by accident, and it has taken large parts of the internet
offline more than once.

---

## F8 — BGP session flap (dampening behaviour)

**Break:** flap `Gi0/0` on `plu-hq-edge01` five times, 30 s apart.

**Expect:**
- Each flap converges as in F1
- Upstream providers may dampen the prefix, suppressing it for **15–60 minutes**
  after the flapping stops

**The lesson worth internalising:** a physical fault that flaps is much worse than
one that fails cleanly. A dirty fiber connector causing a link to bounce every
few minutes can take a prefix out of the global table for an hour at a time —
long after the flapping has stopped and everything looks healthy locally.

That is a direct line from project 05 (clean your connectors) to a
customer-visible internet outage, and it is why project 03 alerts on
`InterfaceFlapping` at all.

---

## F9 — Recovery

**Break:** restore everything from F1–F8, one at a time.

**Expect:**
- Traffic returns to the primary paths as sessions re-establish
- **Inbound may take significantly longer than outbound**, because you are
  waiting on other networks to re-prefer your HQ announcement

**Verify** that nothing is left in a failed-over state. Check every session, both
directions, and both sites.

**The most commonly skipped test in the plan.** Failover gets rehearsed; failback
does not, and a design that fails over cleanly but never fails back leaves you
running on the backup path indefinitely — usually discovered months later when
the backup fails and there is nothing behind it.

---

## Results

| Case | What breaks | Target | Measured | Notes |
|---|---|---|---|---|
| F1 | Primary transit, physical | < 2 s | | |
| F2 | Primary transit, session only, BFD on | < 2 s | | |
| F2b | Same, BFD off | 9 s (180 s at defaults) | | |
| F3 | DWDM down, hard | no outage | | |
| F4 | DWDM down, silent | < 2 s | | |
| F4b | Same, BFD off | ≥ 40 s | | |
| F5 | Site A total loss | minutes, globally | | |
| F6 | ISP2 entirely | DR offline (expected) | | |
| F7 | Route leak | session drops | | |
| F8 | Flap | dampening observed | | |
| F9 | Recovery | full restoration | | |

Copy `tests/results-template.md` per run and fill it in. A test plan with an
empty results column is a plan, not a test.
