# Failover Test Results — `<date>`

**Platform:** GNS3 / EVE-NG / containerlab / real hardware
**Images / hardware:** ____
**Tester:** ____
**Config commit:** ____

Copy this file per test run. Fill in the measured column even when it matches the
target — a run with only the surprises recorded cannot show that anything
improved.

## Steady state before testing

| Check | Expected | Observed |
|---|---|---|
| BGP sessions established | 9 total | |
| BFD sessions up | 8 | |
| OSPF adjacencies | 4 | |
| Default route next hop | ISP1 via plu-hq-edge01 | |
| 203.0.113.0/24 at isp2-pe2 | AS path 65001 ×4, local-pref 80 | |

## Results

| Case | What breaks | Target | Data plane | Control plane | Pass |
|---|---|---|---|---|---|
| F1 | Primary transit, physical | < 2 s | | | |
| F2 | Primary transit, session only, BFD on | < 2 s | | | |
| F2b | Same, BFD off | 9 s | | | |
| F3 | DWDM down, hard | no outage | | | |
| F4 | DWDM down, silent | < 2 s | | | |
| F4b | Same, BFD off | ≥ 40 s | | | |
| F5 | Site A total loss | minutes globally | | | |
| F6 | ISP2 entirely | DR offline (expected) | | | |
| F7 | Route leak | session drops | | | |
| F8 | Flap × 5 | dampening observed | | | |
| F9 | Recovery | full restoration | | | |

Data plane = packets lost from `ping -i 0.2`. Control plane = the gap between the
first and last relevant log timestamp.

## Per-case detail

### F1

**Method:**

**Ping result:**
```
```

**Log excerpt:**
```
```

**Observations:**

_(repeat per case)_

## Findings

| # | Finding | Severity | Action |
|---|---|---|---|

## Deviations from the expected result

Anything that did not behave as `docs/FAILOVER-TEST-PLAN.md` predicts. Write down
the ones where the *prediction* was wrong as well as the ones where the *design*
was — a test plan that is never corrected is a test plan nobody re-read.

## Conclusion

**Design validated:** yes / no / with caveats

**Follow-up:**
