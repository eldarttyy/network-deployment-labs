# Hands-On Practice Log

**Status: no entries yet.**

This file is the honest half of this project, and it is deliberately empty until
there is something true to put in it.

Everything else in `05-fiber-otdr-log/` — the loss budget maths, the OTDR
interpretation guide, the termination procedure, the calculator and its 20
tests, the worked test records — is knowledge work that can be done correctly
without ever touching a fusion splicer. It is all real and all useful, and none
of it is the same thing as having spliced fiber.

**This is the one gap a document cannot close.** A résumé line that implies
hands-on fiber time without hands-on fiber time is the kind of claim that
collapses in the first two minutes of a technical interview, and it takes the
credibility of everything else with it. Better to say plainly: I understand the
theory, the standards, the arithmetic, and the failure modes; here is the tooling
I built to prove it; I have not yet had bench time, and here is my plan to get
it.

---

## How to get bench time

In rough order of accessibility:

| Route | What it costs | What you get |
|---|---|---|
| **Community / technical college** | A course fee. Often continuing-education, no enrollment needed | Splicer, cleaver, OTDR, OLTS, and an instructor. The highest-value option by a distance. |
| **Union or trade apprenticeship open house** | Usually free | A few hours on real equipment, plus people to ask |
| **Manufacturer training** (Corning, AFL, Fluke Networks) | Fee, sometimes free at trade shows | Certification with a recognized name on it |
| **BICSI Installer 1 / Technician** | Fee | The credential hiring managers in this space actually recognize |
| **Contractor ride-along** | Ask | Watch a real splice job. Bring coffee, ask before touching anything, and be useful. |
| **Fiber optic test kit, used** | $200–600 for a VFL, power meter, source, and inspection scope | You can measure and clean, but not splice. Still enough to do real work on patch cords. |
| **Splice-on connectors / mechanical splice kit** | ~$150 | Termination practice without a $3,000 splicer |

The employer for this role is far more likely to be impressed by "I took a
16-hour fiber course at the community college and here are my splice loss numbers
from the bench" than by anything written here — because the first is a fact and
the second is preparation.

---

## Template for an entry

Copy this per session. Record the bad ones. A log of only successful splices is
not a practice log, it is a highlight reel, and the whole value of a practice log
is watching the numbers improve.

```markdown
## Session N — YYYY-MM-DD · <location> · <hours>

**Equipment:** splicer make/model · cleaver · OTDR/OLTS · scope
**Instructor / supervisor:**
**Fiber:** SM or MM, type

### Splices

| # | Cleave angle A | Cleave angle B | Estimated loss (dB) | Re-splices | Notes |
|---|---|---|---|---|---|
| 1 | | | | | |

**Best:** ____ dB   **Worst:** ____ dB   **Mean:** ____ dB   **Re-splice rate:** ___%

### Terminations

| # | Type (pigtail splice / splice-on / mechanical) | Inspection result | Measured loss (dB) |
|---|---|---|---|

### Measurements

Before/after cleaning on at least one deliberately contaminated connector —
the single most instructive measurement in fiber work, because the number is
usually much larger than people expect.

| Connector | Loss before cleaning | Loss after | Δ |
|---|---|---|---|

### What went wrong

The most valuable section. Be specific.

### What I would do differently
```

---

## Targets to work toward

Not arbitrary — these are roughly what a working technician's numbers look like.

| Metric | Beginner | Competent |
|---|---|---|
| Mean fusion splice loss | < 0.15 dB | < 0.05 dB |
| Re-splice rate | < 30% | < 10% |
| Cleave angle | < 1.0° | < 0.5° |
| Time per splice, including tray | ~10 min | ~3 min |
| End faces passing first inspection | — | > 80% |

Track the mean, not the best. Anyone can produce one 0.02 dB splice; the job is
producing forty of them in a cold closet at the end of a long day.

---

## What is claimed, and what is not

**Claimed:** loss budget calculation, standards knowledge (TIA-568.3-D, IEC
61300-3-35 inspection grading, 802.3 channel insertion loss), OTDR trace
interpretation including dead zones, gainers, ghosts and bidirectional
averaging, termination and cleaning procedure, safety practice, and test
documentation to a standard someone could audit.

**Not claimed:** hands-on fusion splicing, hands-on OTDR operation, or any
measurement in this repository having come from real hardware. Every number in
`logs/2023-*.md` and `logs/2025-*.md` is a constructed example, labeled as such
at the top of each file.

When bench time happens, it goes here, with real numbers including the bad ones —
and this section gets rewritten to say what actually changed.
