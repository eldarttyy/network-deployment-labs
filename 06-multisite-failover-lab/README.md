# 06 — Multi-Site BGP Failover Lab

Two sites, three transit circuits, one DWDM long-haul link, and a test plan for
breaking all of them.

## Why this project

The rest of this repository is about the physical layer: racking switches,
pulling fiber, measuring loss, labeling ports. This project answers the question
that justifies all of it — **what is the redundancy actually protecting against,
and does it work?**

The answer turns out to be more interesting than "BGP fails over". The central
finding, which the whole lab is built around:

> A DWDM or long-haul circuit usually fails *without the link going down*. The
> transponder keeps the client-side interface up at both ends while the span in
> the middle is dead. The router sees a healthy link. Without BFD you wait out
> the BGP hold timer — 180 seconds at IOS defaults — forwarding traffic into a
> black hole the entire time, while monitoring shows the interface up and the
> session established.

That is worse than an outage, because everything looks fine. Test case F4 is
that scenario, and the same test with BFD disabled is the argument for BFD.

## Everything here runs offline

```bash
python3 -m unittest discover -s tests -q     # 27 tests, no lab, no dependencies
```

The tests parse the IOS configs and assert the design invariants that are
**invisible until a failover**:

- Every BGP neighbor has a matching remote-as
- iBGP is a full mesh, sourced from loopbacks, with `next-hop-self`
- Every eBGP peer has BFD, an authentication password, a maximum-prefix guard,
  and **both** route-maps
- Every outbound route-map ends in an explicit `deny`
- Only the /24 aggregate is announced — never a per-site more-specific
- Local preference ranks the three exits correctly, and only the DR site prepends
- Long-haul interfaces have BFD, and the timers are not so aggressive they flap
- Addressing agrees with `docs/TOPOLOGY.md`
- No real credential has been committed

A config review catches these too, on a good day, if the reviewer is fresh. The
tests run in 11 ms every time.

## What's here

| Path | Purpose |
|---|---|
| `docs/TOPOLOGY.md` | Diagram, addressing, ASNs, routing policy, convergence design |
| `docs/FAILOVER-TEST-PLAN.md` | 9 test cases: what breaks, what should happen, how to measure, what a different result would mean |
| `docs/BUILD-GUIDE.md` | GNS3/EVE-NG, containerlab, and real hardware — with the failure-injection tricks for each |
| `configs/site-a/` | `plu-hq-edge01` (ISP1 + DWDM), `plu-hq-edge02` (ISP2) |
| `configs/site-b/` | `plu-dr-edge01` (ISP2 POP B + DWDM) |
| `configs/transit/` | Three provider-edge routers, including a realistic customer filter |
| `tests/test_design.py` | The 27 invariant tests |
| `tests/results-template.md` | The form for recording an actual run |

## The design, in one table

| Path | Local pref (outbound) | Announcement (inbound) |
|---|---|---|
| ISP1 via plu-hq-edge01 | 200 — primary | /24, no prepend |
| ISP2 via plu-hq-edge02 | 150 — secondary, same site | /24, no prepend |
| ISP2 via plu-dr-edge01 | 100 — last resort | /24, prepend ×3, plus ISP2's de-preference community |

Two mechanisms on the DR announcement because neither works alone. AS-path
prepending is a *hint* — any network with its own local-pref policy ignores it,
since local preference is evaluated before AS path length. The community is
honoured directly by ISP2 and is far stronger, but only with that one provider.

**You do not control inbound path selection. You influence it.**

## Three things this lab is designed to teach

**1. The link light is not the service.** (F2, F4) A provider can stop forwarding
with the link up. A DWDM span can fail with both client ports up. BFD is the only
thing that notices in under a second.

**2. "Redundant" is a procurement question, not a config question.** (F6) The
design has three circuits and two sites and looks resilient on a diagram. The DR
site's only transit is ISP2, whose two POPs share one backbone and one company.
Two circuits from the same carrier down the same conduit is one circuit with two
invoices — and that is answerable *before* the money is spent, which is the best
possible time to ask.

**3. A flapping physical fault is worse than a clean failure.** (F8) A dirty
fiber connector that bounces a link every few minutes can get your prefix
dampened upstream and suppressed from the global table for an hour at a time —
long after the flapping stopped and everything looks healthy locally.

That last one is a direct line from project 05 (clean your connectors) to a
customer-visible internet outage, and it is why project 03 alerts on
`InterfaceFlapping` at all.

## How this connects to the other projects

- **Project 03** monitors these links. `ICMPProbeFailing` and `UplinkDown` are
  the alerts that fire during F1 and F3.
- **Project 04** supplies the interface descriptions (`UPLINK:` prefixes and
  circuit IDs in every description here) and the cable schedule that records
  which conduit each circuit is actually in — the record that answers F6's
  diversity question.
- **Project 05** explains why the physical links fail in the first place, and
  the commissioning numbers that let you tell "degrading" from "always was".
- **Project 09** is the runbook you follow at 3am when F5 happens for real.

## Skills this demonstrates

- eBGP/iBGP design: full mesh, loopback peering, next-hop-self, IGP for
  reachability only
- Inbound and outbound traffic engineering, and the honest limits of each
- Sub-second convergence: BFD, `fast-external-fallover`, timer tuning, and the
  failure modes each one does and does not cover
- Edge security: prefix filtering, martians, uRPF, maximum-prefix, session
  authentication, and the explicit deny that prevents an accidental transit leak
- Writing a test plan with expected results and a "what it means if it differs"
  column — testing a design rather than admiring it

## Honest scope note

**The lab has not been built or run.** The configs are complete and internally
consistent — the 27 design tests pass — and the test plan is written against the
documented behaviour of BGP, BFD, and OSPF on IOS. The convergence targets
(< 2 s with BFD, 9 s on the shortened hold timer, 180 s at IOS defaults, ≥ 40 s
for the OSPF dead interval) are the *specified* values, not measured ones.

The results tables in `docs/FAILOVER-TEST-PLAN.md` and
`tests/results-template.md` have empty "measured" columns on purpose. When the
lab is built, they get filled in with real numbers including the ones that
disagree with the plan — and emulated timings should be reported as emulated,
because they are optimistic compared to real optics and real forwarding hardware,
and the difference is not small.

Nothing here redistributes a vendor image. IOSv and CSR1000v require your own
Cisco licence; containerlab with FRR is the free path and `docs/BUILD-GUIDE.md`
covers it.
