# 05 — Fiber Loss Budgets, OTDR Interpretation & Practice Log

The arithmetic, the standards, the diagnostic method, and an honest record of
what has and has not been done by hand.

## Why this project

Fiber is where the physical layer stops being forgiving. A copper run that is a
bit long or a bit bent usually still works. A fiber link with one dirty connector
does not, and the failure arrives as intermittent errors months later rather than
as a clean break.

It is also the project where the honest thing to do is say what you have not
done. `logs/practice-log.md` is empty on purpose — see "Honest scope note".

## Everything here runs offline

```bash
python3 -m unittest discover -s tools -q       # 20 tests, stdlib only

# the worked example from the docs
python3 tools/loss_budget.py --length-m 212 --fiber OS2 --wavelength 1310 \
    --connectors 2 --splices 2 --application 1000BASE-LX --measured 0.74

# a whole acceptance test at once
python3 tools/loss_budget.py --links logs/2025-06-12-plu-idf2-mdf-links.csv

# what will this plant support, now and later?
python3 tools/loss_budget.py --length-m 212 --fiber OS2 --connectors 2 \
    --splices 2 --what-fits
```

## What's here

| Path | Purpose |
|---|---|
| `docs/LOSS-BUDGET.md` | The three budgets people confuse, attenuation and connector figures with sources, worked example, margin, bidirectional testing |
| `docs/OTDR-INTERPRETATION.md` | Trace anatomy, event types, gainers, ghosts, dead zones, settings trade-offs, wavelength diagnostics, a diagnostic sequence |
| `docs/TERMINATION-PROCEDURE.md` | Safety, contamination control, fusion splicing step by step, bend radius, APC vs UPC, acceptance |
| `tools/loss_budget.py` | The calculator. Design budget vs expected vs application limit, with sourced reference tables |
| `tools/test_loss_budget.py` | 20 tests, every assertion worked by hand in the test |
| `logs/TEMPLATE.md` | The test record form |
| `logs/2025-06-12-plu-idf1-mdf.md` | A clean commissioning result |
| `logs/2025-06-12-plu-idf2-mdf.md` | The interesting one: a bad splice found by bidirectional averaging, and rejected despite passing |
| `logs/2023-09-14-mdf-demarc.md` | Carrier handoff, and why APC stock lives in a separate drawer |
| `logs/practice-log.md` | Hands-on record. **Empty**, with a plan to fill it. |

## The three budgets

The single most useful idea in this project, and the source of most fiber
arguments:

| Budget | Question | Source |
|---|---|---|
| **Link loss budget** | What *should* this plant lose? | Your arithmetic: length, connectors, splices |
| **Channel insertion loss** | What does the *application* allow? | IEEE 802.3 for the PMD |
| **Optical power budget** | What can the *optics* survive? | Transceiver datasheet |

A link passes when the measurement beats the application limit. A link is *built
correctly* when the measurement is near the design budget. Those are different
tests, and the tool reports both:

```
strand-05
  design budget (TIA worst case)    2.31 dB
  expected (typical components)     0.73 dB
  1000BASE-LX limit                 4.50 dB   (reach 5000 m)
  measured                          1.61 dB
  margin                            2.89 dB
  verdict                         PASS
  ! margin 2.89 dB is under the recommended 3.0 dB. Passing today; fiber plant
    only gets worse.
  ! measured 1.61 dB is well above the 0.73 dB a well-built link would show.
    Most likely contamination on a connector — clean and re-measure.
```

That strand passed and was rejected anyway. `logs/2025-06-12-plu-idf2-mdf.md`
defends the decision: a 0.94 dB splice is out of spec regardless of what the link
total says, the margin was already thin on day one, and the splicer was still on
site. "It passes" is not the finish line.

## Three things that catch people out

**Count mated pairs, not connector ends.** A patch cord into a panel at each end
is 2 mated pairs. Counting 4 ends adds 1.5 dB of imaginary loss — enough to
reject a good design. There is a test for this.

**Bidirectional averaging is not optional rigour.** An OTDR infers loss from
backscatter, and two fibers with different backscatter coefficients make a splice
read high from one end and low from the other — sometimes as an impossible
*gain*. The IDF2 record shows a splice reading 1.21 dB one way and 0.67 dB the
other. The true value, 0.94 dB, is neither.

**Faster is less tolerant.** 40GBASE-SR4 allows 1.5 dB where 1000BASE-SX allowed
2.6. A plant that carried gigabit for a decade can fail the day it is asked to
carry 40G with nothing physically changed. `--what-fits` answers this before
somebody orders optics.

## How this connects to the other projects

- **Project 04** — every backbone row in the cable schedule has a `test_report`
  column pointing at a log here. A run with no test report is a run nobody has
  proven works; it may carry traffic today, and that is not the same thing.
- **Project 03** — `InterfaceErrors` firing on a fiber uplink is usually the
  first sign of a degrading link, and the commissioning number in these logs is
  what makes "it got worse" a statement rather than a hunch.
- **Project 06** — a failover lab is a test of what happens when a physical link
  dies. This is the project about why they die.

## Skills this demonstrates

- Optical loss budget calculation against TIA-568.3-D and IEEE 802.3, with the
  sources named rather than the numbers asserted
- OTDR trace interpretation: event classification, dead zones and launch cables,
  gainers, ghosts, IOR, wavelength-based bend diagnosis
- Contamination control and inspection to IEC 61300-3-35, which is where most
  fiber faults actually live
- Test documentation an auditor could follow, including what was *not* done
- Turning a standard into a tested tool rather than a remembered rule of thumb

## Honest scope note

**No hardware was touched to produce anything in this repository.** The numbers
in the three test records are constructed examples, labeled as such at the top of
each file. They are internally consistent and reproducible with the calculator —
run the commands and you get the printed output — but they are not measurements.

`logs/practice-log.md` is empty and says so in its first line. It lists concrete
routes to bench time (community college continuing-ed is the best value by a
distance) and the metrics worth tracking once there is something to track.

This is the one gap in this whole repository that a document cannot close, and
overstating it would be the fastest way to lose the credibility that the rest of
the work earns. The correct claim in an interview is: *I understand the budgets,
the standards, the instruments, and the failure modes, and I built the tooling to
prove it — I have not had bench time yet, and here is my plan.*
