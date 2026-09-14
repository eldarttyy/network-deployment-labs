# Labeling Standard

**Status:** adopted
**Applies to:** all telecommunications spaces, pathways, racks, panels, cables,
and work-area outlets at PLU-HQ
**Based on:** ANSI/TIA-606-C, Class 2 (a single building with multiple
telecommunications spaces)
**Owner:** Network Infrastructure
**Review:** annually, and on any change to the space or rack numbering

---

## 1. Why this document exists

Every hour spent tracing an unlabeled cable is an hour that a label would have
saved, and the person paying that hour is never the person who skipped the label.

More concretely, three things depend on this standard being followed and are
degraded when it is not:

- **Alerting.** Project 03's `UplinkDown` alert matches on interface descriptions
  beginning `UPLINK:`. Inconsistent descriptions mean uplink failures that do not
  alert.
- **Auditing.** Project 02's compliance policy checks port descriptions. It can
  only check a format that exists.
- **Remote hands.** Project 09's procedure has a remote technician confirm a port
  by reading its label back. If the label is missing or ambiguous, the safe
  version of that procedure is impossible and someone is guessing in a live rack.

A labeling standard is an operational control. It is not paperwork.

---

## 2. The identifier scheme

Read left to right, largest container to smallest. Every identifier is uniquely
resolvable on its own — you never need to know where you found a label to know
what it means.

```
   PLU  -  IDF2  -  R01  -  PP02  -  14
   │       │        │       │        │
   site    space    rack    equip    port
```

| Element | Format | Examples | Rule |
|---|---|---|---|
| **Site** | 3–4 uppercase letters | `PLU`, `NORTH` | One per building. Fixed at the campus level. |
| **Space** | `MDF` or `IDF<n>` | `MDF`, `IDF1`, `IDF2` | One MDF per building. IDFs numbered by floor, then sequence: IDF2 is not "the second IDF", it is the IDF on floor 2. Two on one floor: `IDF2A`, `IDF2B`. |
| **Rack** | `R<nn>` | `R01`, `R02` | Zero-padded, two digits, numbered left to right as you face the row from the room's main entrance. Never renumber. |
| **Equipment** | 2 letters + `<nn>` | `SW01`, `PP02`, `PD01` | Type code (below) plus a sequence within the rack, numbered **top to bottom**. |
| **Port** | 2–3 digits, zero-padded | `01`, `14`, `104` | Matches the number silkscreened on the hardware. Never invent your own numbering. |

### Equipment type codes

| Code | Equipment |
|---|---|
| `SW` | Ethernet switch |
| `RT` | Router |
| `FW` | Firewall |
| `PP` | Copper patch panel |
| `FP` | Fiber patch panel / LIU |
| `PD` | Power distribution unit |
| `UP` | UPS |
| `SV` | Server |
| `CM` | Cable manager (labeled only if it needs to be referenced) |

### Work-area outlets

The faceplate label is what a user reads over the phone, so it names the jack's
**origin**, not its own location — that is what makes it useful:

```
   IDF2-PP02-14
```

The same string is printed on the patch panel port it lands on. A user reading
their jack label and a technician reading the panel port see the identical
string. That is the entire trick, and it removes the most common source of
error during a remote-hands request.

### Cables

A cable is identified by its two ends, origin first, separated by a solidus:

```
   PLU-IDF2-R01-SW01-47 / PLU-MDF-R01-SW01-01
```

Labeled at both ends, within 300 mm (12 in) of the connector, on a
self-laminating wrap or a heat-shrink sleeve. On a permanent link (in the wall),
the cable ID is the outlet ID — the run is identified by where it terminates,
because that is the only part anyone can see.

---

## 3. Interface descriptions on the device

The identifier scheme extends into the switch configuration. This is where the
labeling standard stops being a facilities document and starts being enforceable
by machine.

```
interface GigabitEthernet1/0/14
 description AP:IDF2-PP02-14 Rm2140 ceiling AP

interface TenGigabitEthernet1/1/1
 description UPLINK:PLU-MDF-R01-SW01-Te1/1/1 Po1 member

interface GigabitEthernet1/0/48
 description TRUNK:PLU-IDF2-R01-SW02-Gi1/0/48
```

**Format:** `<ROLE>:<far-end identifier> <free text>`

| Role prefix | Use for |
|---|---|
| `UPLINK:` | A link toward the distribution or core layer |
| `TRUNK:` | A switch-to-switch link that is not an uplink |
| `AP:` | Wireless access point |
| `PHONE:` | VoIP handset |
| `USER:` | Standard work-area port |
| `SRV:` | Server or appliance |
| `MGMT:` | Out-of-band management |
| `SPARE:` | Cabled, terminated, tested, not in service |
| `RSVD:` | Reserved for a known future use — say what, and when |

The role prefix is not decoration. Project 03's alert rules and project 02's
compliance rules both match on it, so the prefixes are effectively an API between
the cabling documentation and the monitoring system.

A port with no description is a finding, not a style preference. `tools/validate_records.py`
reports it, and project 02's compliance policy fails on it.

---

## 4. Physical label requirements

| Requirement | Specification |
|---|---|
| Print method | Thermal transfer label printer. **Not** handwritten, not a label written in marker on tape. |
| Copper cable labels | Self-laminating vinyl wrap, white printing field with clear overlaminate |
| Fiber cable labels | Self-laminating wrap or heat-shrink sleeve, applied before termination |
| Panel and equipment labels | Polyester or vinyl, adhesive, on a flat clean surface |
| Font size | Minimum 2.5 mm (10 pt) character height; legible from 600 mm without a flashlight |
| Placement, cables | Both ends, within 300 mm of the connector, oriented to read left-to-right when racked |
| Placement, panels | Above or on the port field; must not be obscured by a seated patch cord |
| Placement, equipment | Front and rear. The rear is the one you will need at 2am. |
| Durability | Must survive 5 years in the space's environment. If it peels, curls, or fades, it did not meet the standard. |

**Both ends. Every time.** A cable labeled at one end is a cable you will trace
anyway, which means the label bought nothing.

---

## 5. Colors

Color is a fast signal, not a substitute for a label. A label is always required.

### Patch cord jackets

| Color | Use |
|---|---|
| Blue | Standard user data |
| White | Voice / VoIP handsets |
| Red | Security, out-of-band management, anything that must not be unplugged casually |
| Yellow | Uplinks and inter-switch links |
| Green | Wireless access points |
| Orange | Demarc / carrier handoff |
| Grey | Temporary. If a grey cord has been in place more than 30 days, it is not temporary and should be replaced with the correct color. |

### Fiber

Fiber jacket color is standardized by fiber type and must not be used for any
other purpose:

| Color | Type |
|---|---|
| Yellow | Single-mode (OS1/OS2) |
| Aqua | Multimode OM3 |
| Erika violet | Multimode OM4 |
| Green connector body | APC polish — **never** mate to UPC |

Do not repurpose fiber jacket colors for departments or VLANs. Someone will read
aqua as OM3 and plug a 10 km single-mode link into it.

---

## 6. Worked examples

An access switch port serving a ceiling AP in room 2140:

```
Outlet faceplate           IDF2-PP02-14
Patch panel port           IDF2-PP02-14      (identical string)
Patch cord (green)         PLU-IDF2-R01-PP02-14 / PLU-IDF2-R01-SW01-14
Switch port label          14
Switch config              description AP:IDF2-PP02-14 Rm2140 ceiling AP
Record                     samples/plu-idf2-port-assignments.csv
```

An uplink from IDF2 to the MDF:

```
Fiber patch panel (IDF2)   PLU-IDF2-R01-FP01-01
Fiber patch panel (MDF)    PLU-MDF-R01-FP03-09
Patch cord (yellow, SM)    PLU-IDF2-R01-FP01-01 / PLU-IDF2-R01-SW01-Te1/1/1
Switch config (IDF2)       description UPLINK:PLU-MDF-R01-SW01-Te1/1/1 Po1 member
Switch config (MDF)        description UPLINK:PLU-IDF2-R01-SW01-Te1/1/1 Po1 member
Record                     samples/plu-hq-cable-schedule.csv
```

Note that both ends of the uplink describe the *far* end. Reading a description
tells you where the cable goes, not where you already are.

---

## 7. Conformance

An installation conforms when all of the following are true:

- [ ] Every space, rack, and rack-mounted device carries a printed label matching §2
- [ ] Every patch panel port field is labeled, and the numbering matches the hardware silkscreen
- [ ] Every cable is labeled at both ends per §4
- [ ] Every work-area outlet is labeled with its origin identifier
- [ ] Every switch port in service has a description matching §3
- [ ] The port assignment record and cable schedule exist, are current, and match what is physically installed
- [ ] `tools/validate_records.py` passes with no errors

The last one is the point of automating it: conformance is checkable in a second
rather than argued about.

---

## 8. Deviations

Real buildings have history. Where an existing installation does not conform:

1. Record the deviation in `samples/DEVIATIONS.md` — what, where, and why.
2. Do not renumber working infrastructure just to conform. Renumbering a live
   space breaks every record and every user's memory of their own jack ID, and
   the cost lands on people who did nothing wrong.
3. Bring it into conformance at the next scheduled refresh of that space.

A documented deviation is a managed risk. An undocumented one is a trap for
whoever comes next.
