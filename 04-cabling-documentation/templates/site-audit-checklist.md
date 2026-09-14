# Site Audit Checklist — `<SPACE>`

**Space:** ________  **Date:** ________  **Auditor:** ________
**Access arranged with:** ________  **Service desk notified:** ☐

Print this, or open it on a tablet. Tick as you go — an audit reconstructed from
memory in the car afterwards is an audit with holes in it.

Full procedure: `standards/SITE-AUDIT-PROCEDURE.md`.

## Before entering

- [ ] Existing records pulled (port assignments, cable schedule, elevation)
- [ ] Live configs collected (`collect_configs.py`)
- [ ] Access confirmed — keys/badge/escort, and who to call if the door does not open
- [ ] Service desk notified that someone unfamiliar will be in the space
- [ ] Tools: label printer · toner and probe · flashlight · camera · cable tester · patch cords · velcro · console cable

## On arrival — before touching anything

- [ ] Photo: room wide shot
- [ ] Photo: front of each rack
- [ ] Photo: rear of each rack
- [ ] Photo: power (PDUs, UPS, wall feed)
- [ ] Photo: cooling (vent, unit, thermostat)
- [ ] Note intake temperature and the time of day it was taken

## Physical inventory

- [ ] Every rack-mounted device recorded: RU, make, model, serial, hostname
- [ ] Every device labeled front **and** rear
- [ ] Rack elevation filled in (`templates/rack-elevation.md`)
- [ ] Power: each PSU traced to its PDU, outlet, **and feed**
- [ ] Blanking panels noted
- [ ] Airflow direction of each device noted

## Patch panels

- [ ] Every panel labeled and numbered to match its silkscreen
- [ ] One row per port in the record, **including unused ports**
- [ ] Patch cord colors match §5 of the labeling standard
- [ ] Every patch cord labeled at both ends

## Reconciliation

- [ ] `tools/validate_records.py --records <file> --config <collected config>` run
- [ ] Ports up with no record: traced or recorded as `unknown` with the MAC
- [ ] Records with no port: resolved or struck
- [ ] Description drift: resolved, and noted which side was wrong
- [ ] VLAN drift: resolved

## Fiber

- [ ] Every strand accounted for: in service, spare, or tagged out
- [ ] Acceptance test on file for every backbone run (project 05)
- [ ] Runs with no test on file listed for OTDR
- [ ] Connector types recorded (LC/SC, UPC/APC) — mixing APC and UPC is a
      guaranteed loss problem and an easy one to miss visually

## Housekeeping

- [ ] Bend radius respected — no cord bent tighter than 4× its diameter (copper) or the manufacturer's minimum (fiber)
- [ ] No cable weight hanging on a connector
- [ ] Nothing blocking an intake
- [ ] No abandoned cable (unlabeled, unterminated, unknown) — list it if you cannot remove it
- [ ] Floor clear; no cable across a walking path

## Before leaving

- [ ] Everything you unplugged is plugged back in — verify by link light, not by memory
- [ ] Photos taken of anything you changed
- [ ] Labels printed and applied for everything you could
- [ ] Door secured

## After

- [ ] Records committed to git, commit message = space + date + auditor
- [ ] Diagrams updated from the redline
- [ ] **Redline destroyed**
- [ ] Deviations recorded in `samples/DEVIATIONS.md`
- [ ] Findings filed as tickets, one per finding, identifier in the title
- [ ] `last_verified` dates updated
