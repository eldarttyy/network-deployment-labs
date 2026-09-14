# Rack Elevation — `<SITE>-<SPACE>-<RACK>`

**Space:** ________  **Rack:** ________  **Audited:** ________  **By:** ________

Rack units are numbered **from the bottom up**, which is how the rack itself is
numbered. Do not invent a top-down scheme because the diagram reads better that
way — the technician's hand is on the physical rail, not on your diagram.

## Front

```
 RU | Equipment                              | Identifier            | Serial
----+----------------------------------------+-----------------------+----------------
 42 |                                        |                       |
 41 |                                        |                       |
 40 |                                        |                       |
 39 |                                        |                       |
 38 |                                        |                       |
 37 |                                        |                       |
 36 |                                        |                       |
 35 |                                        |                       |
 34 |                                        |                       |
 33 |                                        |                       |
 32 |                                        |                       |
 31 |                                        |                       |
 30 |                                        |                       |
 29 |                                        |                       |
 28 |                                        |                       |
 27 |                                        |                       |
 26 |                                        |                       |
 25 |                                        |                       |
 24 |                                        |                       |
 23 |                                        |                       |
 22 |                                        |                       |
 21 |                                        |                       |
 20 |                                        |                       |
 19 |                                        |                       |
 18 |                                        |                       |
 17 |                                        |                       |
 16 |                                        |                       |
 15 |                                        |                       |
 14 |                                        |                       |
 13 |                                        |                       |
 12 |                                        |                       |
 11 |                                        |                       |
 10 |                                        |                       |
  9 |                                        |                       |
  8 |                                        |                       |
  7 |                                        |                       |
  6 |                                        |                       |
  5 |                                        |                       |
  4 |                                        |                       |
  3 |                                        |                       |
  2 |                                        |                       |
  1 |                                        |                       |
```

## Rear

Record what is actually back there: PDUs, cable managers, the second power feed,
and anything mounted in the rear rails. The rear is where the work happens and
where nobody has documentation.

```
 RU | Equipment                              | Identifier            | Notes
----+----------------------------------------+-----------------------+----------------
    |                                        |                       |
```

## Power

| Device | PSU | Feed | PDU | Outlet | Notes |
|---|---|---|---|---|---|
|  | 1 | A |  |  |  |
|  | 2 | B |  |  |  |

**Both PSUs on the same PDU is not redundancy.** It is two power supplies and one
point of failure, and it is the single most common thing an audit finds in a rack
that everyone believes is redundant. Record the feed for each supply so the next
PDU swap is a maintenance task and not an outage.

## Environment

- Intake temperature: ______ °C, measured at ______ (front, mid-rack)
- Cooling: dedicated / building HVAC / none
- Airflow direction of each device: front-to-back / back-to-front / side
- Blanking panels installed in empty RUs: yes / no

Mixed airflow directions in one rack means one device is inhaling another's
exhaust. Note it even when nothing is failing yet — the failure shows up as a
shortened lifespan eighteen months later, with no obvious cause.

## Capacity

- Free RU (front): ______
- Free RU after allowing for airflow and cable management: ______
- Free switch ports in this rack: ______
- Free panel ports: ______
- Spare fiber strands to this space: ______

The second number is the one to quote when someone asks whether a new device
fits. The first number is a trap: RU that is free but unusable because it is
above the cable manager or would block an intake is not capacity.
