# Fiber Test Record — `<link identifier>`

**Date:** ________  **Technician:** ________
**Work order / ticket:** ________
**Reason for test:** commissioning / repair / troubleshooting / periodic

## Link

| Field | Value |
|---|---|
| End A | _(per project 04's labeling standard, e.g. PLU-IDF2-R01-FP01-01)_ |
| End B | |
| Fiber type | OS1 / OS2 / OM3 / OM4 / OM5 |
| Strand(s) tested | |
| Documented length | ____ m (source: cable schedule) |
| Mated connector pairs | |
| Splices | |
| Pathway | |
| Application | e.g. 1000BASE-LX |

## Instruments

| Instrument | Make / model | Serial | Calibration due |
|---|---|---|---|
| OLTS source | | | |
| OLTS meter | | | |
| OTDR | | | |
| Inspection scope | | | |

An out-of-calibration instrument produces numbers that look exactly like good
ones. Record the calibration date or the whole record is unfalsifiable.

## End face inspection

| End | Before | After cleaning | Grading (IEC 61300-3-35) | Notes |
|---|---|---|---|---|
| A | pass / fail | pass / fail | | |
| B | pass / fail | pass / fail | | |

## Tier 1 — OLTS insertion loss (the acceptance number)

Reference method: 1-jumper / 3-jumper _(state which — it changes the result by
roughly one connector pair, which is most of a short link's budget)_

| Wavelength | A→B (dB) | B→A (dB) | Average (dB) | Limit (dB) | Pass |
|---|---|---|---|---|---|
| 1310 nm | | | | | |
| 1550 nm | | | | | |

## Tier 2 — OTDR

**Settings:** pulse width ____ ns · range ____ m · averaging ____ s · IOR ______
**Launch cable:** ____ m  **Receive cable:** ____ m
_(If none: say so explicitly. A short-link trace with no launch cable does not
measure the near-end connector, and that is the connector most likely to be
dirty.)_

### Event table — 1310 nm, A→B

| # | Distance (m) | Type | Loss (dB) | Reflectance (dB) | Notes |
|---|---|---|---|---|---|
| 1 | | | | | |

### Event table — 1310 nm, B→A

| # | Distance (m) | Type | Loss (dB) | Reflectance (dB) | Notes |
|---|---|---|---|---|---|
| 1 | | | | | |

### Bidirectional averages

| Event | A→B (dB) | B→A (dB) | True loss (dB) |
|---|---|---|---|
| | | | |

_Any event showing a gain in one direction is a backscatter artifact, not a real
gain. The average is the true value — see `docs/OTDR-INTERPRETATION.md`._

## Budget check

```bash
python3 tools/loss_budget.py --name '<link>' --length-m ____ --fiber ____ \
    --wavelength ____ --connectors ____ --splices ____ \
    --application ____ --measured ____
```

Paste the output:

```
```

## Result

**Verdict:** PASS / FAIL / CONDITIONAL
**Margin:** ____ dB

**Findings:**

**Actions taken:**

**Follow-up required:**

## Attachments

- [ ] `.sor` trace files, both directions, both wavelengths — **archive these**,
      not just the PDF. The PDF says it passed; the trace is what lets someone
      re-analyse the link in three years with a different question.
- [ ] End face inspection images
- [ ] Photos of any repair

## Record updates

- [ ] `04-cabling-documentation/samples/*-cable-schedule.csv` — `tested` date and `test_report` path
- [ ] Splice count updated if this was a repair _(a repaired link has a different
      budget than the one that was designed — update the record or the next
      person will measure against the wrong number)_
- [ ] Deviations recorded if the link was accepted out of spec
