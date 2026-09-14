# Redline — IDF2 audit, 2026-07-22

A worked example of the redline process from
`standards/SITE-AUDIT-PROCEDURE.md`.

**A redline is temporary by definition.** It is the delta between what the
records claim and what you found. Once it is merged into the records and the
diagrams, you destroy it. Keeping "the marked-up copy" alongside the clean copy
is how a team ends up with two sources of truth, and the stale one always wins
the argument at 2am because it is the one somebody printed.

This file survives in the repo only because it is an example of the format.

---

## Conventions

| Mark | Meaning |
|---|---|
| ~~strikethrough~~ | Recorded, but not there |
| **bold** | There, but not recorded |
| `→` | Changed from / to |
| `?` | Observed but not identified — must be resolved before merge |

Every line gets a disposition before this document is merged and destroyed.
A `?` that reaches the merge is a finding, not a footnote.

---

## Source data

```bash
# what the switch says
cd ../02-network-automation
python3 scripts/collect_configs.py -i inventory/lab.yaml --pattern plu-idf2-sw02 \
    --archive /tmp/audit --offline

# what the records say vs. what the switch says
cd ../04-cabling-documentation
python3 tools/validate_records.py \
    --records samples/plu-idf2-port-assignments.csv \
    --config ../02-network-automation/mock_devices/plu-idf2-sw02/show_running_config.txt \
    --device plu-idf2-sw02
```

The validator produced the port-level findings below. Everything else came from
standing in the closet with a flashlight, which is still the only way to find
half of it.

---

## Port assignments — `plu-idf2-port-assignments.csv`

### Rows 6–29 · Gi1/0/1 through Gi1/0/24

`description drift between the record and the device (24)`

Records say `USER:IDF2-PP02-NN Rm2NNN data+voice`. Device says
`ACCESS - DATA+VOICE` on all 24.

**Disposition:** the *records* are right and the *device* is stale — this closet
was never brought onto the current description standard. The records were written
against the standard during the 2024 audit; nobody pushed the change to the
switch.

Fix on the device, not in the records:

```bash
cd ../02-network-automation
python3 scripts/push_config.py -i inventory/lab.yaml \
    --template templates/port_descriptions.j2 --limit plu-idf2-sw02      # dry run
python3 scripts/push_config.py -i inventory/lab.yaml \
    --template templates/port_descriptions.j2 --limit plu-idf2-sw02 --apply
```

Note which way this went. The reflex is to "fix the documentation" because the
device is assumed authoritative. That is right for *what is physically
connected* and wrong for *how it should be labeled* — the standard is
authoritative for the latter, and the device is just out of date.

### Row 30 · ~~IDF2-PP02-49 / Gi1/0/49~~

`record references an interface the device does not have`

Recorded as in-service, Rm2049. There is no Gi1/0/49 — the switch is a 48-port
unit. The record predates a hardware replacement.

**Disposition:** traced the jack in Rm2049. It lands on **PP01 port 12**, not
PP02 port 49, and patches to **plu-idf2-sw01 Gi1/0/12**. The 2024 record was
wrong at the time it was written.

- ~~`PLU,IDF2,R01,PP02,49,IDF2-PP02-49,Rm2049,...,plu-idf2-sw02,GigabitEthernet1/0/49`~~
- **`PLU,IDF2,R01,PP01,12,IDF2-PP01-12,Rm2049,CAT6,plu-idf2-sw01,GigabitEthernet1/0/12,USER,130,blue,in-service,USER:IDF2-PP01-12 Rm2049 data+voice,2026-07-22,corrected 2026-07-22; was recorded as PP02-49 which does not exist`**

Relabel the faceplate in Rm2049. The user has been reading `IDF2-PP02-49` to the
service desk for two years, and every one of those calls started with somebody
looking at the wrong port.

### Row 31 · `idf2-pp2-9` / `gi1/0/9`

Format errors on nearly every column: `idf2`, `R1`, `PP2`, `9`, `gi1/0/9`, and a
description that predates the standard. Notes say "added by hand during a move;
never verified".

**Disposition:** the jack is real and in service. The record is right about
*what* and wrong about *how it is written*. Rewrite to conform — this is
`samples/DEVIATIONS.md` material only if it cannot be fixed, and it can.

- ~~`PLU,idf2,R1,PP2,9,idf2-pp2-9,Rm2009,CAT6,plu-idf2-sw02,gi1/0/9,...`~~
- **`PLU,IDF2,R01,PP02,09,IDF2-PP02-09,Rm2009,CAT6,plu-idf2-sw02,GigabitEthernet1/0/9,USER,130,blue,in-service,USER:IDF2-PP02-09 Rm2009 data+voice,2026-07-22,`**

Duplicate check: row 14 already covers PP02-09. This row is a **duplicate**
created during the move, not a new port. Delete it rather than rewriting it —
the validator's duplicate check would have caught it as soon as the format was
fixed, which is a decent argument for fixing format errors first.

### **Gi1/0/25 – Gi1/0/48 · 24 ports in service, no record**

`configured port has no record (24)`

All 24 carry `ACCESS - DATA+VOICE` and are in VLAN 130. Nobody documented them.

**Disposition:** traced 18 of 24 against `show mac address-table` and LLDP within
the time available:

| Ports | Identified as | Record as |
|---|---|---|
| Gi1/0/25–36 | Rm2025–Rm2036 work-area jacks, PP02 25–36 | `USER:` |
| Gi1/0/37–40 | Ceiling APs, Rm2140/2150/2160/2170 | `AP:` |
| Gi1/0/41–42 | ? MAC OUI resolves to a printer vendor; no LLDP | **?** |
| Gi1/0/43–46 | No MAC learned, link down, patched | **?** |
| Gi1/0/47–48 | Uplink members to MDF | `UPLINK:` |

**Unresolved:** Gi1/0/41–46. Recorded as `status=unknown` with the MAC address in
the notes rather than guessed at. An honest UNKNOWN with a MAC attached is worth
more than a confident guess — the guess will be believed by the next person, and
they will act on it.

Follow-up ticket: trace 41–46 with a tone generator at the next closet visit.

---

## Rack elevation — `diagrams/idf2-r01-elevation.md`

- **Both PSUs of both switches land on PD01 (single A feed).** Not previously
  recorded. This is the highest-severity finding of the audit and it is not a
  cabling record problem at all — it is a redundancy problem that only became
  visible because somebody wrote down where each power cord goes.
- ~~"UPS load-tested 2024"~~ → no evidence, no record, nobody remembers. Recorded
  as never verified.
- **RU 21 blanking panel present; RU 1–3, 5–12, 22–24 unblanked.** Added.

---

## Diagram — `diagrams/plu-hq-topology.md`

- Strand 5 of the IDF2 backbone: **tagged out**, failed acceptance at 0.94 dB.
  Added to the risk table and to the cable schedule notes.
- **The OM4 legacy run to IDF2 has no acceptance test on file.** Added to the
  risk table. Scheduled for OTDR — project 05.
- ~~"IDF2 backbone via riser RC-2"~~ → **RC-1**. Both backbones share one riser.
  The old diagram showed diverse paths that do not exist, which is the most
  dangerous class of documentation error: it does not cause an outage, it causes
  someone to *decide* something is safe when it is not.

---

## Merge checklist

- [x] Port assignment CSV updated
- [x] Rack elevation updated
- [x] Topology diagram updated
- [x] Cable schedule updated (strand 5 tagged out)
- [x] `tools/validate_records.py` re-run — remaining findings are the 6 untraced ports, recorded as `unknown`
- [x] Tickets filed: trace Gi1/0/41–46; B-feed PDU for IDF2; UPS load test; relabel Rm2049
- [x] Faceplate in Rm2049 relabeled
- [ ] **Destroy this redline**  ← the step everyone skips
