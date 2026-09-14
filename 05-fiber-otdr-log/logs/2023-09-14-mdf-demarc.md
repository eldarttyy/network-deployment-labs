# Fiber Test Record — PLU-MDF-R01-FP03 ↔ DEMARC-R01-FP01

**Date:** 2023-09-14  **Technician:** carrier field tech, witnessed in-house
**Work order:** carrier order CX-884213
**Reason for test:** carrier handoff acceptance

> **Constructed example.** Plausible numbers, not measurements from real
> hardware.

Kept because it is the shortest record here and it makes one point worth
remembering: **you witness the carrier's acceptance test, and you keep your own
copy.**

## Link

| Field | Value |
|---|---|
| End A | PLU-MDF-R01-FP03 (ports 01–06) |
| End B | DEMARC-R01-FP01 (carrier side) |
| Fiber type | OS2 single-mode |
| Documented length | 38 m |
| Mated connector pairs | 2 |
| Splices | 0 |
| Connector polish | **APC both ends** — green bodies, orange patch cords |
| Application | carrier-provided; 1000BASE-LX equivalent |

## Tier 1 — OLTS insertion loss

| Strand | 1310 avg | 1550 avg | Limit | Pass |
|---|---|---|---|---|
| 1 | 0.52 | 0.44 | 4.50 | yes |
| 2 | 0.55 | 0.47 | 4.50 | yes |
| 3 | 0.51 | 0.43 | 4.50 | yes |
| 4 | 0.53 | 0.45 | 4.50 | yes |
| 5 | 0.58 | 0.49 | 4.50 | yes |
| 6 | 0.54 | 0.46 | 4.50 | yes |

Expected 0.51 dB (38 m, 2 pairs, no splices). Everything within 0.07 dB.

## Notes

**APC, and only APC.** Both ends are angled-polish, green connector bodies, and
the patch cords on this link are orange per the labeling standard's demarc
convention. A UPC patch cord mated into an APC bulkhead here would produce an
air gap, terrible return loss, and a real chance of damaging both ferrules — and
it is an easy mistake, because a blue LC cord physically fits a green LC
bulkhead perfectly well.

The stock of orange APC cords is kept in the MDF, separately from the blue UPC
cords, for exactly this reason. Segregating the parts is more reliable than
remembering the rule at 2am.

## Result

**Verdict:** 6 of 6 strands **PASS**.

**Findings:** none.

**Actions taken:** strands 1–2 in service for the carrier circuit. 3–6 spare.

## Attachments

- [x] Carrier's test report PDF (`CX-884213-acceptance.pdf`) — filed
- [ ] `.sor` files — carrier declined to provide. **Recorded as a gap**: if this
      circuit degrades, there is no baseline of ours to compare against, and the
      only trace of record belongs to the party we would be disputing with.
