# 08 — Ticket Triage Automation

A rules engine that reads a ticket, works out how bad it is, decides who should
have it, and shows its working.

## Why this project

"Managing work through a ticketing system" is a preferred qualification on most
infrastructure job descriptions, and almost everyone answers it by listing Jira
as a tool. This answers it with a policy and an engine that applies it.

The more interesting reason: triage is where a lot of operational damage happens.
A ticket routed to the wrong queue costs a day. A site outage filed as a P3
because the user wrote it politely costs a lot more. And a triage tool that
guesses without explaining itself gets overridden until nobody uses it.

## Everything here runs offline

```bash
python3 -m unittest discover -s tests -q       # 36 tests
python3 triage.py --tickets samples/tickets.json
```

```
PRI  TICKET    QUEUE               CATEGORY          SUMMARY
----------------------------------------------------------------------------------
P1   TKT-1002  network-oncall      connectivity      Whole 2nd floor is down - nobody...
P1   TKT-1003  network-oncall      outage            [FIRING:1] DeviceDown plu-idf2-sw01
P1   TKT-1007  facilities          default           Burning smell from the network...
P1   TKT-1008  network-oncall      circuit           Carrier circuit CX-884213 flapping
P2   TKT-1009  voice               voice             My desk phone has no dial tone
P2   TKT-1011  network-engineering performance       Intermittent connectivity in room...
P3   TKT-1001  field-services      connectivity      No link light on jack IDF2-PP02-14
...
P1: 4  P2: 2  P3: 5  P4: 4    (15 tickets)
```

And, for any ticket, why:

```bash
python3 triage.py --tickets samples/tickets.json --explain TKT-1011
```

```
TKT-1011  Intermittent connectivity in room 2140 again - third time this month
  priority   P2   (impact=individual, urgency=high)
  category   performance
  queue      network-engineering
  tags       performance, recurring, needs-root-cause
  extracted  outlet_id=IDF2-PP02-14, space=IDF2, room=2140
  SLA        respond within 60 min, resolve within 8 h

  why:
    - extracted outlet_id=IDF2-PP02-14, space=IDF2, room=2140
    - category=performance — matched '\b(slow|latency|...|intermittent|flapping)\b'
    - impact=individual — nothing matched, using the default
    - urgency=high — matched '\b(intermittent|dropping|flapping|...)\b'
    - priority=P3 — matrix[individual][high]
    - queue=network-engineering — routing for category performance
    - override repeat-offender: raised to P2 — The third ticket for the same port
      in a month is not three incidents. It is one unresolved problem being closed
      three times, and closing it a fourth time will not help.
```

## What's here

| Path | Purpose |
|---|---|
| `rules/triage.yaml` | **The policy.** Extraction patterns, categories, impact and urgency axes, the priority matrix, overrides, routing, SLA targets |
| `triage.py` | The engine. ~350 lines, PyYAML the only dependency |
| `samples/tickets.json` | 15 tickets spanning every priority, including three from project 03's alerting |
| `tests/test_triage.py` | 36 tests, including a golden corpus and policy-integrity checks |

## Design decisions worth defending

**Priority is derived, never set.** Impact (site / closet / group / individual)
× urgency (critical / high / medium / low) → a matrix. "This feels like a P1" is
not a policy and it is not repeatable at 3am. The matrix is written out in full
rather than computed from weights, because the corner cases are judgement calls
and they should be visible:

- **site + low urgency = P3, not P4.** Anything touching the whole site gets
  looked at the same day even when it sounds cosmetic. That is where the "I
  noticed one uplink LED is off" tickets live, and they are the cheapest outage
  you will ever prevent.
- **individual + critical = P3, not P2.** One person completely down is real and
  is not a site emergency. Saying so out loud is what stops P2 from meaning
  nothing.

**It never lowers a priority a human set.** It can raise one. Automation that
quietly de-prioritises somebody's judgement gets switched off, and it deserves
to be. There is a test for this.

**Nothing is ever auto-closed or auto-merged.** Auto-close is how a real outage
gets filed as a duplicate and disappears.

**Every decision cites the rule that made it,** including the *reason* the
override exists. A tool that cannot explain itself gets overridden until nobody
uses it. Every override in the policy must carry a reason — there is a test that
fails the build if one does not, because an override with no stated reason is
somebody's preference and will be argued about forever.

**It is a rules engine, not a classifier.** The output is reproducible,
arguable, and diffable; when it gets something wrong you can point at the line
that did it. That is worth more than accuracy on the ambiguous cases, because the
ambiguous cases are where a human should be looking anyway.

## Category order is load-bearing

First match wins, so the ordering encodes real routing decisions:

| Ticket | Wrong category | Right category | Cost of getting it wrong |
|---|---|---|---|
| "Please patch 4 drops, network and phone needed" | voice | move_add_change | Scheduled work sits in the voice fault queue |
| "New AP will not power up... no PoE" | wireless | power | Wireless team looks at RF; the problem is watts |
| "My desk phone has no dial tone" | move_add_change | voice | A real fault filed as a request |

`power` and `move_add_change` are evaluated *before* `wireless` and `voice` for
exactly this reason, and the tests pin it down so a later regex tweak cannot
quietly undo it.

## Why the extraction works

```
"No link light on jack IDF2-PP02-14 in room 2140"
      -> outlet_id=IDF2-PP02-14, space=IDF2, room=2140
```

That only works because the identifiers are standardised. **This is the return on
project 04's labeling standard**: a user who quotes their jack ID has handed the
engine the site, the closet, the panel, and the port, and the ticket routes
itself. A user who says "the internet is broken in my office" has not, and no
amount of cleverness in this file fixes that.

The same applies to alerts: `DeviceDown`, `InterfaceErrors`, and `PoEBudgetHigh`
are matched by name, because project 03's alert names are already a controlled
vocabulary and are a far better signal than the prose around them.

## The tests are the policy's regression suite

The code is simple; the *policy* is what needs protecting. `tests/` contains:

- **A golden corpus** — the expected priority, category, and queue for all 15
  sample tickets. Tuning a regex to fix one ticket cannot silently change how a
  different class is handled, which is precisely how keyword-based triage systems
  drift until nobody trusts them.
- **Policy integrity checks** — every category has a queue, every matrix row
  covers every urgency, exactly one default per axis, the last category matches
  everything, every regex compiles, every override states a reason.

That second group catches the dangerous edit: a policy change that is
syntactically valid and silently sends a whole class of ticket to the wrong
place.

## How this connects to the other projects

- **Project 03** — Alertmanager's webhook receiver is the natural ticket source.
  The three `[FIRING:1]` samples are the shape those arrive in; `source:
  monitoring` plus `severity` is trusted over anything the text says, because an
  alert that survived a `for:` duration and inhibition is a measurement, not a
  user's guess.
- **Project 04** — the labeling standard is what makes extraction possible, and
  audit findings are filed as tickets with the identifier in the title so they
  route themselves.
- **Project 02** — the `new-deployment` tag exists because problems on freshly
  provisioned gear are usually configuration, not failure. Run the compliance
  check first; it takes 30 seconds and resolves a large share of them.
- **Project 09** — the remote-hands runbook is the procedure a field-services
  ticket turns into.

## Skills this demonstrates

- Incident classification as a written, reviewable, version-controlled policy
  rather than tribal knowledge
- Impact × urgency prioritisation, and the discipline to write the awkward cells
  down instead of leaving them to the mood of whoever is on the desk
- Building automation people will actually trust: explainable, conservative
  about overriding humans, and never destructive
- Testing a *policy*, not just code — golden corpora and integrity invariants

## Honest scope note

This reads a JSON file and prints a table. It does not talk to Jira, ServiceNow,
or any other system. That is deliberate for a portfolio piece — the interesting
and portable part is the policy and the reasoning, and an integration would be a
few dozen lines of API glue that only works against one vendor's instance.

The sample tickets are constructed, and written to exercise the awkward cases
(the patching request that mentions phones, the AP that will not power up, the
burning smell, the third ticket for the same port). The category patterns are
tuned to that corpus; against a real ticket queue you would tune them against
real text, keep the golden corpus updated as you go, and expect the first month
to be mostly corrections.
