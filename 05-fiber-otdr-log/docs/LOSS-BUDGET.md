# Fiber Loss Budgets

The arithmetic behind "will this link work", and the three different numbers
people confuse with each other.

---

## The three budgets

Almost every argument about a fiber link comes from two people using the word
"budget" for different quantities.

| Budget | Question it answers | Where the number comes from |
|---|---|---|
| **Link loss budget** | How much loss *should* this cable plant have? | Your own arithmetic: length, connectors, splices |
| **Channel insertion loss** | How much loss is this *application* allowed to tolerate? | The Ethernet standard (802.3) for the specific PMD |
| **Optical power budget** | How much loss can these *transceivers* survive? | The transceiver datasheet: min TX power − RX sensitivity |

A link passes when:

```
measured loss  ≤  channel insertion loss allowed by the application
                  (which is always ≤ the optical power budget of the optics)
```

and the **link loss budget** is what tells you whether the measured value is
*reasonable* — i.e. whether the plant is built correctly, or is passing by luck.

A link that measures 2.1 dB when the budget says 0.9 dB will still pass a 10GBASE-LR
application with room to spare. It is also telling you something is wrong, and
that something will get worse. Do not sign off on it because the light gets
through.

---

## Calculating the link loss budget

```
budget (dB) = (length_km × attenuation_dB_per_km)
            + (connector_pairs × loss_per_connector)
            + (splices × loss_per_splice)
```

### Fiber attenuation

| Fiber | Wavelength | TIA-568.3-D maximum | Typical actual |
|---|---|---|---|
| OS2 single-mode, inside plant | 1310 nm | 1.0 dB/km | 0.35 dB/km |
| OS2 single-mode, inside plant | 1550 nm | 1.0 dB/km | 0.22 dB/km |
| OS2 single-mode, outside plant | 1310 nm | 0.5 dB/km | 0.35 dB/km |
| OS2 single-mode, outside plant | 1550 nm | 0.5 dB/km | 0.22 dB/km |
| OM3 / OM4 multimode | 850 nm | 3.5 dB/km | 2.5 dB/km |
| OM3 / OM4 multimode | 1300 nm | 1.5 dB/km | 0.8 dB/km |

Use the **standard maximum** when designing (you are proving the worst case is
acceptable) and the **typical** when judging whether a measured result is
suspicious.

For a 200 m backbone the fiber itself contributes 0.07–0.2 dB. On any indoor
run, the connectors dominate — which is why cleaning matters more than anything
else you can do.

### Connectors and splices

| Element | TIA-568.3-D maximum | Typical good | Notes |
|---|---|---|---|
| Connector pair (mated) | 0.75 dB | 0.2–0.3 dB | Count *pairs*, not connector ends |
| Fusion splice | 0.3 dB | 0.02–0.10 dB | A fusion splice over 0.15 dB deserves a second look |
| Mechanical splice | 0.3 dB | 0.10–0.20 dB | |

**Count mated pairs, not ends.** A patch cord plugged into a panel on each end of
a link is 2 mated pairs, not 4 connectors. Getting this wrong doubles your
budget and is the most common arithmetic error in this whole document.

---

## Channel insertion loss by application

The number the link actually has to beat. Always confirm against the specific
transceiver datasheet — these are the 802.3 values.

| Application | Fiber | Max distance | Max channel insertion loss |
|---|---|---|---|
| 1000BASE-SX | OM3 | 300 m | 2.6 dB |
| 1000BASE-LX | OS2 | 5 km | 4.5 dB |
| 1000BASE-LX | OM3 (with conditioning cord) | 550 m | 2.4 dB |
| 10GBASE-SR | OM3 | 300 m | 2.6 dB |
| 10GBASE-SR | OM4 | 400 m | 2.9 dB |
| 10GBASE-LR | OS2 | 10 km | 6.2 dB |
| 25GBASE-SR | OM4 | 100 m | 1.9 dB |
| 40GBASE-SR4 | OM4 | 150 m | 1.5 dB |
| 40GBASE-LR4 | OS2 | 10 km | 6.7 dB |
| 100GBASE-LR4 | OS2 | 10 km | 6.3 dB |

Two things to notice, because both bite people who are used to gigabit:

1. **Faster is less tolerant.** 40GBASE-SR4 allows 1.5 dB where 1000BASE-SX
   allowed 2.6. A plant that has carried gigabit happily for a decade can fail
   the moment it is asked to carry 40G, with nothing physically changed.
2. **Parallel optics (SR4, and MPO trunks generally) have almost no headroom.**
   One dirty MPO connector is the whole budget. MPO connectors are also much
   harder to clean well than LC, and far more often skipped.

---

## Worked example — PLU-IDF2 to MDF

```
Media:               OS2 single-mode, inside plant
Length:              212 m  = 0.212 km
Wavelength:          1310 nm
Mated connector pairs: 2     (LIU at each end)
Fusion splices:      2       (pigtails spliced to the backbone at each end)
Application:         1000BASE-LX
```

**Design budget** (TIA maxima — the worst case that must still work):

```
fiber      0.212 km × 1.0 dB/km  = 0.212 dB
connectors 2 × 0.75 dB           = 1.500 dB
splices    2 × 0.3 dB            = 0.600 dB
                                 ---------
                                   2.312 dB
```

**Expected** (typical values — what a well-built link should actually measure):

```
fiber      0.212 × 0.35          = 0.074 dB
connectors 2 × 0.25              = 0.500 dB
splices    2 × 0.08              = 0.160 dB
                                 ---------
                                   0.734 dB
```

**Application limit:** 1000BASE-LX over OS2 = 4.5 dB.

So: the design budget (2.31 dB) is comfortably inside the application limit
(4.5 dB) — the link is viable. A measurement near 0.73 dB is a well-built link.
A measurement of 2.2 dB passes the application but is at the TIA worst case with
0.21 m of fiber in it, which means something is wrong. Clean it and re-measure
before accepting.

Run it:

```bash
python3 tools/loss_budget.py --length-m 212 --fiber OS2 --wavelength 1310 \
    --connectors 2 --splices 2 --application 1000BASE-LX --measured 0.74
```

---

## Margin, and why "it passes" is not the finish line

```
margin = application limit − measured loss
```

Aim for **≥ 3 dB margin** on a new install where the budget allows it. Fiber
plant degrades: connectors get dirty every time somebody unplugs one, splices
age, and a repair after a cable strike adds two splices and a connector pair
that were not in the original design.

A link commissioned at 0.2 dB under the limit is a link that will fail within its
service life, and it will fail as intermittent errors rather than as a clean
outage — the expensive kind to diagnose. Project 03's `InterfaceErrors` alert is
usually the first sign.

---

## Bidirectional testing, and gainers

Always test **both directions** and average. Two reasons:

1. An OTDR measures backscatter, and backscatter coefficients differ slightly
   between two fibers joined at a splice. A splice between fibers with different
   backscatter can read as a **gain** — the trace shows the signal getting
   stronger across a splice, which is not physically possible for a passive
   event. This is a "gainer", it is a measurement artifact, and it is a known
   phenomenon rather than a broken OTDR.
2. Averaging the two directions cancels the artifact and gives the true splice
   loss:

```
true loss = (loss_A→B + loss_B→A) / 2
```

A gainer in one direction always shows an inflated loss in the other. If you test
one direction only and see a gainer, you will record a splice as better than it
is. If you see the inflated side only, you will chase a splice that is fine.

---

## What to test with, and when

| Instrument | Measures | Use it for |
|---|---|---|
| **Light source + power meter (OLTS)** | End-to-end insertion loss, in dB | **Acceptance.** This is the number that certifies the link. TIA Tier 1. |
| **OTDR** | Loss and reflectance of each event, with distance | **Diagnosis** and documentation of the plant. TIA Tier 2. |
| **Visual fault locator (VFL)** | Red light out of a break | Finding a break in a patch cord or the first few metres |
| **Inspection scope** | Contamination on the end face | Before every single mating. See `docs/TERMINATION-PROCEDURE.md`. |

**An OTDR is not an acceptance test.** It measures backscatter and infers loss;
an OLTS measures the actual light that arrives. Acceptance is an OLTS number. An
OTDR trace is how you find out *where* the loss is when the OLTS number is bad —
and it is the baseline you will want in three years when the link starts
erroring.

Take both on a new install. The OTDR trace costs ten extra minutes now and is the
only thing that will tell you, later, whether an event was always there.
