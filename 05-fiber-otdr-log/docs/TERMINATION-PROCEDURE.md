# Fiber Termination & Cleaning Procedure

Fusion splicing a pigtail is the default for building work: it gives the lowest
loss, the highest consistency, and it is the only method whose result you can
predict before you make it.

---

## Safety first, and this is not boilerplate

- **Never look into a fiber end, a connector, or a port.** Not with the naked
  eye, not "just for a second". 1310 and 1550 nm are invisible and pass straight
  to the retina. Use a video inspection scope with a filter, or a card
  detector. There is no warning sensation before damage.
- **Disconnect the far end / disable the transmitter** before working on a live
  fiber.
- **Fiber shards.** Cleaved offcuts are a few hundred microns of glass, nearly
  invisible, and they embed in skin and stay there. Work over a dark mat, use a
  scrap container with a lid, never let one touch a fingertip, and do not eat or
  drink at the work surface. Sweep the area with tape when you finish.
- **Isopropyl alcohol** is flammable. Use the 99% wipes or a proper dispenser,
  not a bottle open next to a fusion splicer's arc.
- **Fusion splicer arc** — do not operate in an explosive atmosphere. Read the
  manual for your unit's specific warnings, which vary more than you would
  expect.

---

## Contamination is the whole game

A 9 µm single-mode core is smaller than most dust particles. A single speck
sitting on the core can cost more loss than 5 km of fiber, and mating a dirty
connector grinds the contamination into **both** end faces — so one careless
mating turns one dirty connector into two.

**Inspect → clean → inspect → mate.** Every time. Including new patch cords
straight out of the bag: the dust caps are not clean, they are dust *caps*.

| Step | Do this |
|---|---|
| Inspect | Video scope at 200× or 400×. IEC 61300-3-35 grading — zero defects in the core zone. |
| Clean | Dry first: a click-type cleaner or a lint-free cassette. Wet only if dry fails: 99% IPA on a lint-free wipe, then dry immediately. |
| Inspect | Again. Cleaning can move contamination onto the core rather than remove it. |
| Mate | Only when it is clean. If it is not clean after three attempts, replace the cord. |

Also clean the **bulkhead / adapter**, not just the cord. A clean cord mated into
a dirty adapter is a dirty cord.

**Never mate a wet connector.** IPA left in the ferrule dries into a residue ring
exactly where you do not want one.

---

## Fusion splicing a pigtail

1. **Prepare the work area.** Dark mat, good light, shard container, splicer on
   and warmed up, correct splice program selected (SM/MM, and the fiber type).
2. **Strip.** Remove 30–40 mm of the 250 µm coating with a proper stripper. Never
   a knife.
3. **Clean the bare fiber.** Lint-free wipe with 99% IPA, one direction, one
   pass. Do not reuse the wipe area.
4. **Slide the splice protection sleeve on now.** Onto the pigtail side, before
   cleaving. Every splicer has produced a perfect splice with the sleeve on the
   bench next to it; it is a rite of passage and it costs you the splice.
5. **Cleave.** A good cleaver, blade position rotated on schedule, cleave length
   per the splicer (usually 10–16 mm). The splicer will show you the cleave angle
   — under 0.5° is good, over 1.0° means re-cleave. Do not argue with it.
6. **Load, close, splice.** Do not touch the cleaved end to anything between
   cleaving and loading. Anything.
7. **Read the estimated loss.** Under 0.05 dB is good, under 0.10 dB is
   acceptable, over 0.15 dB should be re-done. The estimate is *inferred* from
   the image, not measured — treat it as a screen, not as the result.
8. **Proof test**, then slide the sleeve over the splice and heat-shrink it.
9. **Coil into the splice tray**, respecting the minimum bend radius. Secure so
   no weight or movement reaches the splice.
10. **Record it** in the log: strand, estimated loss, cleave angles, re-splices.

**Record the re-splices.** A strand that took four attempts is telling you
something about that fiber, that cleaver, or that technician, and only the log
will remember.

---

## Bend radius

| Condition | Minimum bend radius |
|---|---|
| Single-mode patch cord, no load | 10× cable OD (commonly ~30 mm) |
| Single-mode patch cord, under tension | 20× cable OD |
| Bend-insensitive (G.657.A2) | ~7.5 mm, but do not design to it |
| Copper Cat6/6A | 4× cable OD |

Bend-insensitive fiber is a tolerance, not a licence. Design to the standard
radius; let the bend-insensitive spec absorb the mistakes that happen anyway.

A macrobend shows up as extra loss that is **worse at 1550 nm than 1310 nm** —
see `OTDR-INTERPRETATION.md`. That wavelength comparison is how you find a bend
without opening a single tray.

---

## Connector polish types

| Polish | Connector body | Typical return loss | Use |
|---|---|---|---|
| UPC | Blue (SM) | −50 dB | Standard building fiber |
| APC | **Green** | −65 dB | PON, RF video, anything reflection-sensitive |

**Never mate APC to UPC.** The 8° angled face cannot make physical contact with a
flat one. You get a large air gap, terrible loss, and a real chance of damaging
both ferrules. Green connector body means APC — this is the one color convention
in the entire plant that is never worth ignoring.

---

## Acceptance testing

Do not consider a termination finished until it is tested:

1. **Inspect** every end face. Scope, not eyeball.
2. **OLTS insertion loss**, both directions, at both wavelengths for SM.
3. **OTDR trace**, both directions, with a launch cable — for the baseline as
   much as for the test.
4. **Compare to the budget.** `tools/loss_budget.py` does the arithmetic.
5. **Record it.** `logs/TEMPLATE.md`, committed to git, referenced from the
   cable schedule in project 04.

A termination with no test record is a termination nobody can trust later. It may
carry traffic today; that is not the same thing, and the difference surfaces at
2am three years from now when somebody needs to know whether that event was
always there.
