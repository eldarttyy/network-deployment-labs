# Rack Elevation — PLU-IDF2-R01

**Space:** IDF2 (floor 2 telecom closet)  **Rack:** R01
**Audited:** 2026-07-22  **By:** Network Infrastructure

A worked example of `templates/rack-elevation.md`. Note the findings section at
the bottom: an elevation that only records what is correct is a picture, not an
audit.

## Front

```
 RU | Equipment                              | Identifier            | Serial
----+----------------------------------------+-----------------------+----------------
 24 | (empty)                                |                       |
 23 | (empty)                                |                       |
 22 | (empty)                                |                       |
 21 | blanking panel                         |                       |
 20 | Fiber LIU, 12F OS2 + 12F OM4           | PLU-IDF2-R01-FP01     | n/a
 19 | horizontal cable manager, 2U           | PLU-IDF2-R01-CM01     | n/a
 18 | Cat6 patch panel, 48 port              | PLU-IDF2-R01-PP01     | n/a
 17 | Cat6 patch panel, 48 port              | PLU-IDF2-R01-PP02     | n/a
 16 | horizontal cable manager, 1U           | PLU-IDF2-R01-CM02     | n/a
 15 | Cisco C9300-48P                        | PLU-IDF2-R01-SW01     | FOC2447L0AD
 14 | horizontal cable manager, 1U           | PLU-IDF2-R01-CM03     | n/a
 13 | Cisco C9300-48P                        | PLU-IDF2-R01-SW02     | JPE2312X0ZZ
 12 | horizontal cable manager, 1U           | PLU-IDF2-R01-CM04     | n/a
 11 | (empty — reserved for third switch)    |                       |
 10 | (empty — reserved for third switch)    |                       |
  9 | (empty)                                |                       |
  8 | (empty)                                |                       |
  7 | (empty)                                |                       |
  6 | (empty)                                |                       |
  5 | (empty)                                |                       |
  4 | UPS, 1500 VA, 2U                       | PLU-IDF2-R01-UP01     | 3B1924X00417
  3 | (UPS continued)                        |                       |
  2 | (empty)                                |                       |
  1 | (empty)                                |                       |
```

Switches are separated by a 1U cable manager each rather than stacked directly.
It costs 2 RU in a rack with 9 free, and it buys a bend radius that a 48-port
switch's worth of patch cords cannot otherwise have.

## Rear

```
 RU | Equipment                              | Identifier            | Notes
----+----------------------------------------+-----------------------+----------------
 20 | vertical manager, left                 | —                     | fiber only
 15 | SW01 rear: PSU1, PSU2, stack ports     | —                     | stack ports unused
 13 | SW02 rear: PSU1, PSU2, stack ports     | —                     | stack ports unused
  4 | PDU, 8× C13, vertical, right rail      | PLU-IDF2-R01-PD01     | A feed only
```

## Power

| Device | PSU | Feed | PDU | Outlet | Notes |
|---|---|---|---|---|---|
| SW01 | 1 | A | PD01 | 01 | |
| SW01 | 2 | A | PD01 | 02 | **finding — see below** |
| SW02 | 1 | A | PD01 | 03 | |
| SW02 | 2 | A | PD01 | 04 | **finding — see below** |
| UP01 | 1 | A | wall | — | UPS feeds PD01 |

## Environment

- Intake temperature: 27 °C, measured front mid-rack, 14:30 on a weekday
- Cooling: building HVAC only, no dedicated unit
- Airflow: all devices front-to-back, consistent
- Blanking panels: partial (RU 21 only)

## Capacity

- Free RU (front): 11
- Free RU after airflow and cable management: 6
- Free switch ports: 47 of 96
- Free panel ports: 71 of 96
- Spare fiber strands to MDF: 9 of 12 OS2 (strand 5 tagged out), 12 of 12 OM4

## Findings

| # | Finding | Severity | Action |
|---|---|---|---|
| 1 | Both PSUs of both switches land on PD01, single A feed | High | Not redundant. A PDU failure or a tripped breaker takes the whole closet. Add a B-feed PDU, or at minimum split PSU2 of each switch onto a separate circuit. |
| 2 | Empty RUs are mostly unblanked | Low | Exhaust recirculates through the open RU. Install blanking panels. Cheap, and the graph in project 03 will show the difference. |
| 3 | UPS runtime never verified under load | Medium | A UPS nobody has load-tested is a battery of unknown capacity. Schedule a test, record the result here. |
| 4 | 24 ports in service with no port assignment record | Medium | Trace and record. See the validator output in the project README. |

Findings 1 and 3 are the ones that turn into an outage. Finding 2 is the one
that gets fixed first because it takes ten minutes — note the difference and
resist it.
