# 04 — Structured Cabling & Redline Documentation

A labeling standard, an audit procedure, the records that come out of it, and a
tool that checks the records against the live network so they cannot quietly rot.

## Why this project

Site audits and documentation are the least glamorous line on a deployment
technician's job description and the one that separates people who have done the
work from people who have read about it.

The angle that makes this more than a folder of Word documents: **documentation
that nothing checks is documentation that is already wrong.** So the labeling
standard here is written as regexes as well as prose, the port records are CSV
rather than a spreadsheet nobody can diff, and `tools/validate_records.py`
reconciles them against the actual switch configs.

## Everything here runs offline

```bash
# a conformant closet — 0 errors
python3 tools/validate_records.py \
    --records samples/plu-idf1-port-assignments.csv \
    --config ../02-network-automation/mock_devices/_default/show_running_config.txt

# a closet that has drifted — this is what a real audit looks like
python3 tools/validate_records.py \
    --records samples/plu-idf2-port-assignments.csv \
    --config ../02-network-automation/mock_devices/plu-idf2-sw02/show_running_config.txt \
    --device plu-idf2-sw02
```

```
ERROR   description drift between the record and the device  (24)
        plu-idf2-port-assignments.csv:6, :7, :8, :9, :10, :11, … (+18 more)
        e.g. GigabitEthernet1/0/1: record 'USER:IDF2-PP02-01 Rm2001 data+voice'
                                 / device 'ACCESS - DATA+VOICE'
        the physical layer is the truth. Find out which of these describes it,
        then fix both the record and the device

ERROR   record references an interface the device does not have  (2)
ERROR   outlet_id does not match the labeling standard
WARNING last_verified is empty
INFO    configured port has no record  (24)
======================================================================
34 error(s)  1 warning(s)  26 info
```

Findings collapse by kind — 24 ports with the same stale description is one
finding across 24 ports, not 24 findings. Same reasoning as project 02: a report
nobody reads to the end catches nothing.

`samples/REDLINE-EXAMPLE.md` works every one of those findings through to a
disposition.

## What's here

| Path | Purpose |
|---|---|
| `standards/LABELING-STANDARD.md` | The identifier scheme (ANSI/TIA-606-C Class 2), physical label requirements, color conventions, conformance checklist |
| `standards/SITE-AUDIT-PROCEDURE.md` | How to audit a closet you have never seen, in the order that survives being interrupted |
| `templates/port-assignment.csv` | Per-port record, one row per panel port including unused ones |
| `templates/cable-schedule.csv` | Backbone and inter-rack runs, with test reports |
| `templates/rack-elevation.md` | Front, rear, power **by feed**, environment, and real capacity |
| `templates/site-audit-checklist.md` | The tick-list you carry into the closet |
| `samples/plu-idf1-port-assignments.csv` | A conformant closet |
| `samples/plu-idf2-port-assignments.csv` | A closet that has drifted, on purpose |
| `samples/plu-hq-cable-schedule.csv` | Backbone schedule including a strand that failed acceptance |
| `samples/REDLINE-EXAMPLE.md` | A worked redline, from findings to dispositions to merge |
| `samples/DEVIATIONS.md` | Accepted non-conformance, with review dates |
| `diagrams/plu-hq-topology.md` | Mermaid physical and logical topology, plus a known-risk register |
| `diagrams/idf2-r01-elevation.md` | A filled-in elevation with findings |
| `tools/validate_records.py` | Format + consistency + reconciliation, stdlib only |

## The idea worth stealing: the identifier is the interface

```
Faceplate in Rm2140          IDF2-PP02-14
Patch panel port             IDF2-PP02-14        ← the identical string
Switch config                description AP:IDF2-PP02-14 Rm2140 ceiling AP
Prometheus label             ifAlias="AP:IDF2-PP02-14 Rm2140 ceiling AP"
Port assignment record       IDF2-PP02-14
```

One string, printed on a faceplate, silkscreened onto a record, pushed into a
switch config, scraped into a metric label. A user reads it off their wall plate
and the technician can find it in five seconds without a tone generator.

That is what makes the labeling standard an operational control rather than
paperwork:

- **Project 02** enforces the description format in `rules/compliance.yaml`
  ("Interface descriptions follow the labeling standard"). A convention nobody
  checks is a convention nobody follows.
- **Project 03** matches `UPLINK:` / `TRUNK:` prefixes in `ifAlias` to decide
  which interfaces are worth alerting on. Sloppy descriptions mean uplink
  failures that do not page anyone.
- **Project 09** has a remote technician read a port label back before touching
  it. That safety step only works if the label exists and is unambiguous.

Break the standard in one place and three other things degrade — quietly, in
ways that look like unrelated problems months later.

## The redline discipline

`samples/REDLINE-EXAMPLE.md` demonstrates the part most teams get wrong:

1. Audit produces a **redline** — the delta between records and reality.
2. Every marked item gets a **disposition**. Which side was wrong, and why.
3. Records and diagrams are updated.
4. **The redline is destroyed.**

Step 4 is the one everybody skips, and skipping it is how a team ends up with a
clean copy and a marked-up copy that disagree. The stale one always wins the
argument at 2am, because it is the one somebody printed.

The example also shows a case where the *device* was wrong and the *record* was
right — worth reading, because the reflex is always to "fix the documentation."
The physical layer is authoritative for what is connected. The standard is
authoritative for how it is labeled. Those are different questions.

## Skills this demonstrates

- Structured cabling standards (ANSI/TIA-606-C identifiers, 568 media types)
  applied to a real building rather than quoted
- Site audit as a repeatable procedure with a defined "done"
- Turning a documentation standard into an automated check, in two places
  (this validator and project 02's compliance policy)
- Records in git: diffable, reviewable, attributable, and dated
- Honest treatment of unknowns — `status=unknown` with a MAC address beats a
  confident guess, because the guess gets believed and acted on

## Honest scope note

PLU-HQ, its closets, and its port assignments are a **constructed example**,
consistent with the device inventory used across projects 01–03. The findings in
`REDLINE-EXAMPLE.md` are real outputs of `validate_records.py` against the mock
configs in project 02, not invented for the narrative — run the commands above
and you will get them.

What this is not: an audit of a real building. If you use this on a real site,
replace the samples with your own records, and put the actual audit date and
auditor on them. A record with no date and no name is a record nobody can weigh.
