# 07 — PoE Power Budget Calculator

Will this switch actually power everything you are about to plug into it?

## Why this project

Because the answer is not obvious, and getting it wrong is expensive in a
specific and annoying way: the phones and APs are already on the truck.

The trap, in one paragraph:

> A switch allocates PoE **by class**, not by measured draw. Plug 24 class-4
> access points into a C9300-48P with a single 715 W supply and the switch
> reserves 30 W each — 720 W against a 437 W budget. The first fourteen come up.
> The fifteenth does not. On most platforms this is not announced loudly; the
> switch denies power to the lowest-priority port and logs it. Somebody finds a
> dead AP the next morning.

And the reason it is hard to catch: those same 24 APs would only *draw* about
370 W, which fits comfortably. `show power inline` shows hundreds of watts of
headroom right up until the moment the next device does not power up.

This is small, and it is the project that most directly reuses a real 250+ VoIP
phone and PoE deployment — turning it into a tool instead of a résumé bullet.

## Everything here runs offline

```bash
python3 -m unittest discover -s tests -q      # 25 tests, stdlib only

python3 poe_budget.py --plan data/plu-idf1-plan.csv --check-redundancy
```

```
plu-idf2-sw02  C9300-48P · 1x PWR-C1-715WAC · single
  PoE budget available            437 W
  allocated by class              656 W   <- this is what fills the budget
  expected typical draw           447 W   <- this is what show power inline reports
  headroom                       -219 W   (0 more class-4 device(s))
  utilization                   150%
  ports                            28 of 48
  verdict                     FAIL
  by class:
    class 2:   8 device(s),     56 W allocated
    class 4:  20 device(s),    600 W allocated
  ! over budget by 219 W. The switch will power devices until the budget is
    exhausted and then deny the rest — usually the lowest-priority port, quietly,
    with only a log message. Expect someone to find a dead device the next morning.
  ! allocated 656 W vs typical draw 447 W — a 209 W gap. `show power inline` will
    report roughly 447 W used and look like it has room. It does not: the budget
    is allocated, not measured. Configure LLDP power negotiation to reclaim most
    of this gap.
  ! redundancy: single power supply. A PSU failure takes every powered device on
    this switch down, and there is no warning beforehand.
```

Compare a plan against a switch that is already deployed:

```bash
python3 poe_budget.py --plan data/plu-idf1-plan.csv \
    --show-power-inline ../02-network-automation/mock_devices/_default/show_power_inline.txt
```

```
live: the switch reports 1100 W available, the plan assumed 822 W. The installed
      power supplies are not what the plan says — check before you order anything
      based on this.
live: 4 port(s) drawing power, 40 planned. Undocumented devices are the usual
      cause — see project 04's audit procedure.
```

## What's here

| Path | Purpose |
|---|---|
| `poe_budget.py` | The calculator: planning, redundancy check, live comparison |
| `data/device-classes.csv` | PD reference — allocated vs PD max vs typical draw, per device |
| `data/switch-models.csv` | PSE budget by switch model and power supply configuration |
| `data/plu-idf1-plan.csv` | A three-switch deployment plan with three different outcomes |
| `tests/test_poe_budget.py` | 25 tests, including the reference-data sanity checks |

## The three power numbers

Confusing these is the whole problem, so the data file carries all three:

| Number | What it is | Use it for |
|---|---|---|
| `pse_allocated_w` | What the **switch reserves** for the class | **Deciding whether it fits.** This is what fills the budget. |
| `pd_max_w` | What the **device** can draw at its end | Understanding why the two differ — up to ~2.5 W is lost in 100 m of cable, and the PSE has to cover it |
| `typical_draw_w` | What it **actually pulls** in service | Sizing the UPS and the closet's cooling |

Plan against the first. Size the UPS against the third. Never mix them: a switch
with 400 W of "spare" measured draw can still refuse to power the next AP.

**LLDP power negotiation** closes most of the gap — the device tells the switch
what it really needs and the switch reserves that instead of the class maximum.
The tool flags the gap and says so, because it is usually the cheapest fix
available: a configuration change instead of a power supply.

## Two findings the tool produces that people miss

**Combined mode is not redundancy.** Two supplies in `combined` mode give a
bigger budget that depends on *both* of them. Lose one and the budget halves
while the load does not, so the switch starts shedding ports — a PSU failure is
*worse* than it would have been with one supply, because the load was sized
against a budget that needed both. `--check-redundancy` catches it. The choice
between combined and redundant is usually made by accident, by whoever racked the
switch, and it is one of the more consequential accidents available.

**Class mismatches fail quietly.** An 802.3bt class-6 AP on an 802.3at port does
not refuse to boot. It powers up degraded — radios disabled, or the uplink
negotiated down — and gets reported as a wireless problem, then investigated by
people looking at RF instead of watts.

## How this connects to the other projects

- **Project 02** collects the `show power inline` output this tool parses.
  Same fixture, and a test asserts the fixture still parses so a change in one
  breaks the other loudly.
- **Project 03** is the runtime counterpart: `PoEBudgetHigh` fires at 85% of
  measured PSE consumption. This tool answers the same question at planning
  time, when changing the plan is still free.
- **Project 04**'s port assignment records are where the device count for a plan
  comes from — and `--show-power-inline` finding more powered ports than the plan
  expects is a documentation finding, not a power one.
- **Project 10** records which PDU feed each supply lands on, which is the other
  half of the redundancy question this tool asks.

## Skills this demonstrates

- 802.3af/at/bt classes and the PSE/PD/cable-loss distinction, applied rather
  than recited
- Capacity planning that produces a decision ("no, that switch needs a 1100 W
  supply") instead of a number
- Parsing real device output and reconciling plan against reality
- Reference data with sanity tests over it — a typo in a power table produces a
  confident wrong answer, which is worse than an error

## Honest scope note

The PSE budgets in `data/switch-models.csv` and the device figures in
`data/device-classes.csv` are typical published values for planning. **Verify
against the current datasheet before committing to an order** — vendors revise
power draw between hardware revisions of the same model number, and available
PoE wattage can change with a software release.

The arithmetic, the class allocations, and the failure modes are correct and
tested. The specific wattages are a starting point that you should replace with
your own hardware's numbers; the CSV format exists so that is a data edit rather
than a code change.

Nothing here has been validated against a physically over-subscribed switch. If
you get the chance to test one, record what the switch actually did when the
budget ran out — vendors differ in whether they deny the newest port, the
lowest-priority port, or shed several.
