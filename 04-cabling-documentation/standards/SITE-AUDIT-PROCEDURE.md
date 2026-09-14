# Site Audit Procedure

How to walk into a telecommunications space you have never seen, and leave with
records that someone else can act on.

**Time budget:** 2–4 hours per closet for a first audit, 45 minutes for a
re-audit. If you are moving faster than that on a first pass, you are guessing at
something.

---

## Before you go

- [ ] Pull the existing records, however bad they are. A wrong record is still
      a starting point, and the diff between "what we thought" and "what is
      there" is the most valuable output of the audit.
- [ ] Pull the live data. Everything the switch already knows, you should not be
      writing down by hand:

      ```bash
      cd ../02-network-automation
      python3 scripts/collect_configs.py -i inventory/lab.yaml --pattern 'plu-idf2' \
          --archive /tmp/audit
      ```

- [ ] Confirm access: keys, badge, escort, and who to call if the door does not
      open. A locked closet is the most common reason an audit slips a week.
- [ ] Notify. Even a read-only audit means someone unfamiliar is in the room
      with the network in it; tell the service desk so a coincidental outage
      does not get blamed on you, and so a real one you cause gets found fast.

**Tools:** label printer, tone generator and probe, flashlight, camera, cable
tester, mirror or endoscope for reading rear labels, patch cords in the standard
colors, velcro, and a laptop with a console cable.

---

## In the space

Work in this order. It goes from "cannot be undone by later steps" to "can be
redone from photos", so an interrupted audit still leaves usable output.

### 1. Photograph before touching anything

Front of each rack, rear of each rack, wide shot of the room, and a shot of the
cooling and power. Get these before you tidy, before you trace, before you
re-seat anything.

Two reasons, and the second is the important one:

1. You will need to reconstruct details later, and you will not be able to come
   back.
2. If something in the room fails within a week, the photos are the record of
   what it looked like when you arrived. Without them, "the tech was in there
   Tuesday" is the whole investigation.

See project 10 for the photo conventions and file naming.

### 2. Record the physical inventory

For each rack, top to bottom, note the RU position, make, model, serial, and
hostname of every device. Fill in `templates/rack-elevation.md`.

Serial numbers matter more than they look: they are what a support contract, an
RMA, and project 01's ZTP inventory are all keyed on.

### 3. Map the patch panels

For each panel: how many ports, what type (Cat6/Cat6A/fiber), what is labeled,
what is patched, and where the labeled destination claims to be.

Fill in `templates/port-assignment.csv` as you go. One row per port, including
the empty ones — a row that says a port exists and is unused is information, and
"no row" is ambiguous between "unused" and "not audited".

### 4. Reconcile against the live switch data

This is where the audit earns its keep, and where most of the findings come from.

```bash
python3 tools/validate_records.py \
    --records samples/plu-idf2-port-assignments.csv \
    --config /tmp/audit/plu-idf2-sw01.cfg
```

Four failure classes, and each means something different:

| Finding | What it means | What to do |
|---|---|---|
| Port up, no record | Something is connected that nobody documented | Trace it. Do not unplug it to find out what it is. |
| Record exists, port admin-down | A decommission that finished physically and not on paper, or vice versa | Confirm, then reclaim or restore |
| Description does not match record | One of the two is stale | The physical layer is the truth; correct the record and the description |
| Port up, no description | The most common finding by a wide margin | Trace, identify, describe, record |

### 5. Trace anything unknown

Tone and probe for copper, a visual fault locator for fiber. Where a run is
genuinely untraceable in the time available, record it as **UNKNOWN** with what
you do know (panel, port, link state, MAC address, the VLAN it lands in, what the
CDP/LLDP neighbor claims).

```bash
# these three turn most "unknowns" into "knowns" from the CLI, without a probe
show mac address-table interface Gi1/0/14
show lldp neighbors interface Gi1/0/14 detail
show interface Gi1/0/14 | include last input|input packets
```

An honest UNKNOWN with a MAC address attached is worth far more than a guess
written in confident handwriting. The guess will be believed.

### 6. Label what is unlabeled

If you can print it while you are standing there, print it. An audit that
produces a list of things to label later produces a list that stays a list.

### 7. Redline the diagram

Mark up the existing drawing by hand or on a tablet — what is different, what is
gone, what is new. See `samples/REDLINE-EXAMPLE.md` for the conventions and a
worked example.

---

## After

- [ ] Update `samples/*.csv` in git. The commit message is the audit record: date, space, who.
- [ ] Run `tools/validate_records.py` on everything; resolve or record every error.
- [ ] Update the diagrams from the redline. **Then destroy the redline** — two
      sources of truth is the same as none, and the stale one always wins the
      argument at 2am.
- [ ] File findings that need work as tickets, one per finding, with the space
      and port identifier in the title. Project 08's triage rules will route them.
- [ ] Record deviations from the labeling standard in `samples/DEVIATIONS.md`.
- [ ] Note the audit date on the rack elevation and in the port assignment file
      header. A record with no date cannot be trusted, because nobody can tell
      whether it predates the change they are investigating.

---

## What "done" looks like

Someone who has never been in that closet can:

1. Find any user's jack from their room number.
2. Find the switch port that jack lands on, without a tone generator.
3. Tell which ports are free, which are reserved, and which are in use.
4. Tell what every uplink connects to at the far end.
5. Do all of it from git, at 2am, from home.

If any of those five fail, the audit is not finished.
