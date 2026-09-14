# Deviations from the labeling standard

Real buildings have history. This is where non-conformance lives once it has been
found, assessed, and accepted — so that the next person knows it is *known*
rather than discovering it and assuming nobody has looked.

A documented deviation is a managed risk. An undocumented one is a trap.

**Rule:** do not renumber working infrastructure just to conform. Renumbering a
live space invalidates every record and every user's memory of their own jack ID,
and the cost lands on people who did nothing wrong. Bring a space into
conformance at its next scheduled refresh, not on a Tuesday because the standard
says so.

| ID | Location | Deviation | Why it exists | Risk | Disposition | Review |
|---|---|---|---|---|---|---|
| D-001 | IDF2, PP01 | Panel ports labeled `1`–`48` on the panel silkscreen, not zero-padded | Panel predates the standard; the silkscreen is the manufacturer's | Low — records zero-pad, panel does not, so a records-to-panel comparison needs a mental conversion | Accepted. Records remain zero-padded per §2. Replace the panel label strip at next refresh. | 2027-07 |
| D-002 | IDF2, OM4 backbone | Cable carries no ID label at either end | Installed 2019 by a contractor with no standard in force | Medium — an unlabeled backbone in a shared riser is a cable nobody will confidently disconnect, and one somebody may confidently disconnect by mistake | Label at next fiber window, at the same visit as the OTDR test | 2026-10 |
| D-003 | MDF, R01 | Legacy grey patch cords on 6 ports | Emergency moves during the 2024 relocation; "temporary" | Low, but §5 says a grey cord in place over 30 days is not temporary | Replace with the correct colors at the next MDF visit. No urgency; note the date so it does not become permanent by silence. | 2026-09 |
| D-004 | Rm2049 | Faceplate labeled `IDF2-PP02-49`, a port that does not exist | Mislabeled during a 2024 move; the record was written from the label | Medium — every service call from this room started at the wrong port for two years | **Resolved 2026-07-22.** Relabeled `IDF2-PP01-12`; record corrected. Kept here as the example of why a wrong label costs more than no label. | closed |

---

## When to add a row here

Add a deviation when **all** of these are true:

1. It does not conform to the standard.
2. It cannot be fixed now, for a reason you can state in one sentence.
3. Someone would be surprised or misled by it.

If it can be fixed now, fix it — a deviation register that collects things that
took ten minutes to correct is a to-do list pretending to be a risk register, and
it stops being read.

If nobody would be misled, it is not a deviation, it is a preference.
