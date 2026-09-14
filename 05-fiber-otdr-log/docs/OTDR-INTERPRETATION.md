# Reading an OTDR Trace

An OTDR fires a pulse down the fiber and measures what comes back — Rayleigh
backscatter from the glass itself, and Fresnel reflections from anything with an
index change. The trace is a plot of returned power (dB) against distance.

Everything below follows from that one fact, including all the ways it lies to
you.

---

## Anatomy of a trace

```
 dB
  ^
  |\  <- launch reflection (the OTDR's own connector)
  | \___
  |     \____                  the slope IS the fiber attenuation
  |          \__
  |             |\  <- reflective event (connector): a spike, then a drop
  |             | \___
  |                   \_
  |                     |  <- non-reflective event (fusion splice): a step down,
  |                     |___    no spike
  |                         \__
  |                            \
  |                             |\  <- end of fiber: big reflection...
  |                             | \
  |                             |  \____________  ...then the noise floor
  +--------------------------------------------------> distance
```

Read it in this order, every time:

1. **The slope.** Is the fiber attenuation what it should be for this type and
   wavelength? A steep slope on a section means damaged or stressed fiber
   (a bend, a crush, a pinch in a tray).
2. **The events.** Each step down is loss. Each spike is a reflection.
3. **The end.** Does it end where the cable schedule says it should? A trace
   ending at 140 m on a run documented as 212 m is a break at 140 m, and you now
   know where to open the tray.

---

## Event types

| What you see | What it is | Normal value | Concerning |
|---|---|---|---|
| Step down, no spike | Fusion splice | 0.02–0.10 dB | > 0.15 dB |
| Spike + step down | Mated connector pair | 0.2–0.5 dB | > 0.75 dB, or reflectance worse than −35 dB |
| Spike + step down, mid-span | Mechanical splice | 0.1–0.2 dB | > 0.3 dB |
| Sharp increased slope over a span | Macrobend, crush, pinch | — | Any. Find it; it will get worse |
| Step **up** across an event | "Gainer" — a measurement artifact | — | Not real. Test the other direction and average |
| Spike with no loss after it | Ghost — an echo of an earlier strong reflection | — | Not a real event. See below |
| Trace falls into noise | End of fiber, or a break | — | If it is not at the documented length, it is a break |

### Gainers

A splice joining two fibers with slightly different backscatter coefficients can
appear as a *gain*. A passive component cannot amplify light; what you are seeing
is the OTDR inferring loss from backscatter, and the backscatter changing.

**Fix:** test both directions, average the two results. This is not optional
rigour — a one-direction test of a link with a gainer records a splice as better
than it is, and the same splice will read inflated from the other end.

### Ghosts

A strong reflection can bounce back and forth and show up as a phantom event at
a multiple of its distance. Tells:

- It sits at an exact multiple of the distance to a strong reflective event.
- It shows a reflection but **no loss** — the trace level is the same on both
  sides.
- It disappears or moves when you change the pulse width.

A ghost at 424 m on a 212 m link is the far-end connector, seen twice.

---

## Dead zones — the limitation that matters most in a building

After a reflection, the OTDR's receiver is saturated and cannot resolve anything
for a short distance. That distance is the **dead zone**, and it scales with
pulse width.

| Type | What it costs you |
|---|---|
| **Event dead zone** | Two events closer together than this merge into one. Typically 1–5 m. |
| **Attenuation dead zone** | You cannot *measure loss* on an event within this distance of a reflection. Typically 5–15 m. |

Consequences you will hit in an IDF:

- **You cannot measure the near-end connector.** It is inside the launch dead
  zone. This is what a **launch cable** (150 m–1 km of known fiber, sometimes
  called a pulse suppressor) is for: it moves the near-end connector out into
  measurable fiber. Without one, the connector you are most likely to have
  dirtied is the one you cannot see.
- **A receive cable** at the far end does the same for the far-end connector.
- Two panels 3 m apart in the same rack may merge into a single event.

**If someone tests a 200 m building backbone with no launch cable and reports
"0.4 dB total, all good", they measured the middle of the link.** The two
connectors most likely to be dirty were invisible.

---

## Settings, and the trade you are making

| Setting | Small value | Large value |
|---|---|---|
| **Pulse width** | Better resolution, shorter dead zones, less range | More range and a cleaner trace, longer dead zones |
| **Range** | — | Set to ~1.5–2× the expected link length. Too short truncates; too long wastes resolution |
| **Averaging time** | Fast, noisy | Slow, smooth. 30 s is usually plenty in a building; 3 minutes for long haul |
| **Index of refraction (IOR)** | — | **Must match the fiber.** Typically 1.4675–1.4690 for SM at 1310 |

**Get the IOR right or every distance on the trace is wrong.** The OTDR computes
distance from time-of-flight; a 1% IOR error is a 2 m error at 200 m. That is the
difference between "the break is at the third J-hook" and "the break is somewhere
in the tray".

For a short building link: shortest pulse width that reaches the end, 30 s
average, and always a launch cable.

---

## Wavelength choice

Test single-mode at **both 1310 and 1550 nm**. The comparison is the diagnostic:

- **Loss higher at 1550 than 1310** at a specific point → macrobend. Longer
  wavelengths leak out of bends much more readily. This is the standard way to
  find a bend without opening anything.
- **Loss similar at both** → a connector, splice, or contamination.
- **Loss higher at 1310** → unusual. Suspect the measurement before the fiber.

Multimode: test at 850 nm (where nearly all short-reach applications live) and
1300 nm if the plant will carry LX.

---

## What a good report contains

Anyone reading it in three years — very likely you — needs all of this:

- [ ] Date, technician, instrument make/model and calibration date
- [ ] Fiber identification, both ends, per the labeling standard (project 04)
- [ ] Wavelengths tested
- [ ] Direction of each test (A→B and B→A)
- [ ] Settings: pulse width, range, averaging, **IOR**
- [ ] Launch/receive cable lengths used, or an explicit note that none were
- [ ] Event table: distance, type, loss, reflectance
- [ ] Total link loss, bidirectional average
- [ ] The applicable limit, and the pass/fail against it
- [ ] The raw trace file (`.sor`), archived alongside the report

**Archive the `.sor` files.** A PDF summary tells you the link passed. The trace
file is what lets someone re-analyse the link in three years with a different
question, and it is the only way to tell whether an event that looks bad today
was always there.

`logs/TEMPLATE.md` has all of this as a form.

---

## A short diagnostic sequence

**"The link is up but erroring."** Project 03's `InterfaceErrors` alert is often
the way you find out.

1. `show interface transceiver detail` on both ends. Compare Rx power to the
   receiver sensitivity in the datasheet. This is free and takes ten seconds.
2. If Rx power is low: clean both connectors — inspect, clean, inspect, mate.
   Roughly 80% of fiber faults are contamination, and cleaning costs nothing.
3. Re-measure Rx power. If it is fixed, record the before/after in the log.
4. If not: OLTS end-to-end loss, both directions. Compare to the commissioning
   number in the log. This is why the commissioning number matters.
5. If loss is higher than commissioned: OTDR to find *where*. Compare the event
   table to the commissioning trace.
6. Repair, re-test, re-record, and update the cable schedule in project 04 with
   the new splice count — a repaired link has a different budget than the one
   that was designed.

**"The link is down."** Same, but start with a VFL: if red light comes out of a
break in the first few metres, you are done in one minute and did not need to
set up an OTDR.
