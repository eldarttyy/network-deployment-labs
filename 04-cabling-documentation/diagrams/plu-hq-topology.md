# PLU-HQ — Physical topology

**Last updated:** 2026-07-22 (IDF2 audit)
**Source of truth:** this file. Redlines are destroyed once merged here — see
`samples/REDLINE-EXAMPLE.md` for why two sources of truth is the same as none.

Diagrams are Mermaid rather than Visio on purpose. They diff in git, they review
in a pull request, and nobody needs a license to open them. A drawing that only
one person can edit becomes that person's drawing, and then it becomes stale.

---

## Layer 1 — fiber backbone

```mermaid
graph TD
    subgraph MDF["MDF · Rack R01 · main equipment room"]
        MDFSW["plu-mdf-sw01<br/>C9300-48P<br/>10.20.10.31"]
        MDFDIST["plu-mdf-dist01<br/>distribution<br/>10.20.10.2"]
        FP01["FP01<br/>12F OS2 to IDF1"]
        FP02["FP02<br/>12F OS2 to IDF2"]
        FP03["FP03<br/>6F OS2 to demarc"]
    end

    subgraph IDF1["IDF1 · Rack R01 · floor 1 closet"]
        SW11["plu-idf1-sw01<br/>C9300-48P<br/>10.20.10.11"]
        SW12["plu-idf1-sw02<br/>C9300-48P<br/>10.20.10.12"]
        FP1["FP01<br/>12F OS2"]
    end

    subgraph IDF2["IDF2 · Rack R01 · floor 2 closet"]
        SW21["plu-idf2-sw01<br/>C9300-48P<br/>10.20.10.21"]
        SW22["plu-idf2-sw02<br/>C9300-48P<br/>10.20.10.22"]
        FP2["FP01<br/>12F OS2 + 12F OM4 legacy"]
    end

    DEMARC["Carrier demarc<br/>Rack R01"]

    FP1 ---|"145 m · riser RC-1<br/>strands 1-2 in service"| FP01
    FP2 ---|"212 m · riser RC-1<br/>strands 1-2 in service<br/>strand 5 tagged out"| FP02
    FP03 ---|"38 m · tray T-2 / conduit C-9"| DEMARC

    SW11 --- FP1
    SW21 --- FP2
    FP01 --- MDFSW
    FP02 --- MDFSW
    MDFSW --- MDFDIST
    SW11 ---|"Cat6A intra-rack"| SW12
    SW21 ---|"Cat6A intra-rack"| SW22
```

Every edge in this diagram has a row in `samples/plu-hq-cable-schedule.csv`. If
you add a link here and not there, the validator will not catch it — but the next
person who needs the length and the test report will.

---

## Layer 2 — logical uplinks

```mermaid
graph TD
    DIST["plu-mdf-dist01<br/>STP root · VLANs 10/120/130/140/220"]
    MDFSW["plu-mdf-sw01"]
    SW11["plu-idf1-sw01<br/>Po1"]
    SW12["plu-idf1-sw02<br/>Po1"]
    SW21["plu-idf2-sw01<br/>Po1"]
    SW22["plu-idf2-sw02<br/>Po1"]

    DIST --- MDFSW
    MDFSW ---|"Po1 · 2× 1G LACP"| SW11
    MDFSW ---|"Po1 · 2× 1G LACP"| SW12
    MDFSW ---|"Po1 · 2× 1G LACP"| SW21
    MDFSW ---|"Po1 · 2× 1G LACP"| SW22
```

Each access switch reaches the distribution layer over a 2-member LACP bundle on
separate fiber strands. Losing one member costs half the uplink capacity and all
of the redundancy — which is exactly the case project 03's `PortChannelDegraded`
alert exists to catch, because nothing user-visible breaks when it happens.

---

## VLANs

| VLAN | Name | Subnet | Where |
|---|---|---|---|
| 10 | MGMT | 10.20.10.0/24 | All switch management SVIs |
| 120 | USER-F1 | 10.20.120.0/22 | IDF1 edge ports |
| 130 | USER-F2 | 10.20.130.0/22 | IDF2 edge ports |
| 140 | USER-MDF | 10.20.140.0/22 | MDF edge ports |
| 220 | VOICE | 10.20.220.0/22 | Voice VLAN on all edge ports |

The user VLAN differs per closet on purpose: a broadcast domain that spans every
closet in a building makes a single loop everyone's problem, and makes
troubleshooting a matter of guessing which floor.

---

## Known physical-layer risks

Documented rather than hidden, because a risk somebody wrote down is a risk
somebody can schedule.

| Risk | Impact | Status |
|---|---|---|
| Both IDF1 and IDF2 backbones share riser conduit RC-1 | One conduit incident isolates both closets. There is no diverse path. | Accepted. A second riser was quoted and deferred; revisit at the next capital cycle. |
| IDF2 strand 5 failed acceptance (0.94 dB splice) | Reduces spare capacity from 10 to 9 strands. No service impact. | Tagged out in the cable schedule. Re-splice at the next fiber window. |
| IDF2 OM4 legacy run has no acceptance test on file | Unknown loss budget. If it degrades, there is no baseline to compare against. | OTDR scheduled — see project 05. |
| IDF2 closet has no dedicated cooling | Tracks building HVAC; climbs on weekend setback. | Monitored (project 03 `TemperatureHigh`). No action while it stays under 45 C. |
