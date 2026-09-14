# Standard Operating Procedure — Colocation Remote Hands

**Document:** SOP-NET-004
**Version:** 1.2
**Owner:** Network Infrastructure
**Applies to:** all requests for physical work in a colocation facility or a
remote site where the requester is not present
**Review:** annually, and after any incident involving remote-hands work

---

## 1. Purpose and scope

Remote hands means someone else's hands in your rack. You cannot see what they
are touching, they cannot see what you meant, and everything either of you knows
about the rack comes from a document.

This procedure exists because the failure mode is specific and expensive: **the
technician does exactly what you asked, to the wrong port.** Nobody is
incompetent, nothing is broken, and a production service is down. The controls
below are all aimed at that one failure.

**In scope:** installs, decommissions, cable moves, reboots, optic and part
replacement, and any hands-on work performed by a technician who is not the
requester.

**Out of scope:** configuration changes made remotely over the network (project
02), and work performed by the requester in person.

---

## 2. Roles

| Role | Who | Responsible for |
|---|---|---|
| **Requester** | Network engineer or deployment technician | Writing an unambiguous request, verifying the target, authorising execution, confirming the result |
| **Remote technician** | Facility staff or field services | Executing exactly what is written. **Stopping when reality does not match the request.** |
| **Approver** | Change manager or team lead | Approving anything service-affecting |
| **Escalation contact** | Named person, reachable for the whole window | Answering when the technician stops |

**The escalation contact must be a named human who is actually available for the
duration of the window.** A rota address that nobody is watching at 02:00 is not
an escalation contact, and its absence is how a technician ends up guessing.

---

## 3. The four phases

```
   INTAKE          VERIFY           EXECUTE          CONFIRM
   ------          ------           -------          -------
   capture the     prove the        do exactly       prove it worked,
   request in      target is        what is          update the
   writing         what you         written,         records, close
                   think it is      nothing more     the loop
        |               |                |                |
        +--- stop ------+---- stop ------+---- stop ------+
             if unclear       if mismatch      if unexpected
```

Every phase has a stop condition. **Stopping is always cheaper than continuing.**
A technician who stops and asks costs twenty minutes. A technician who guesses
costs an outage plus the investigation plus the trust.

---

## 4. Phase 1 — Intake

### 4.1 Every request must contain

Use `forms/01-intake-form.md`. A request missing any of the following is
returned, not interpreted:

- [ ] **Ticket reference** and change reference if service-affecting
- [ ] **Site**, **room/cage**, **rack** — using the identifiers from project 04's
      labeling standard
- [ ] **Device** by hostname **and** serial number
- [ ] **Rack unit position**
- [ ] **Exact ports or components**, in full form
      (`GigabitEthernet1/0/14`, not "port 14")
- [ ] **What to do**, one numbered step at a time
- [ ] **Expected observable result** for each step ("link light comes on within
      10 seconds")
- [ ] **What must NOT be touched** in the same rack
- [ ] **Window** — start, end, and whether the work is service-affecting
- [ ] **Escalation contact** — name, phone, and availability
- [ ] **Rollback** — how to undo each step
- [ ] **Materials** — what the technician needs, and who supplies it

### 4.2 Write the request the way it will be read

The technician will read it once, standing in a cold room, holding a flashlight,
wearing gloves. Write for that person.

**Bad:**

> Please move the uplink on the IDF2 switch to the other port.

Which switch? Which uplink? Which other port? A helpful technician will make a
reasonable guess and there are four of them.

**Good:**

> **Rack:** PLU-IDF2-R01
> **Device:** plu-idf2-sw01, serial FOC2447L0AD, RU 15
>
> 1. Confirm the device at RU 15 has serial **FOC2447L0AD** on the pull-tab.
>    **STOP and call if it does not.**
> 2. The yellow LC patch cord in port **Te1/1/1** (upper-left SFP cage, leftmost
>    of the four) is labeled
>    `PLU-IDF2-R01-FP01-01 / PLU-IDF2-R01-SW01-Te1/1/1`.
>    Photograph the label and confirm the text matches before unplugging.
> 3. Unplug that cord from **Te1/1/1** only. Leave the far end in the fiber panel.
> 4. Plug it into **Te1/1/2** (the cage immediately to the right of Te1/1/1).
> 5. Expected: link LED on Te1/1/2 goes green within 30 seconds.
> 6. **Do not touch** Te1/1/3 or Te1/1/4, or anything on plu-idf2-sw02 at RU 13.

Three things make the second version work: the serial number as a stop
condition, the label text as a second independent identifier, and an explicit
"do not touch" list.

### 4.3 Never identify a target by only one attribute

A port number alone is not an identifier. Racks get renumbered, devices get
swapped, and "the third one down" depends on where you start counting.

Require at least **two independent identifiers** that a technician can read with
their eyes:

| Primary | Second identifier |
|---|---|
| Hostname | Serial number on the pull-tab or chassis label |
| Rack + RU | Device model and front-panel appearance |
| Port number | The cable label text at that port |
| Cable | Both end labels, per project 04 §2 |

If the second identifier is missing — the cable is not labeled, the serial is
unreadable — that is a **stop condition**, not an inconvenience to work around.
It is also an audit finding for project 04.

---

## 5. Phase 2 — Verify

Verification happens **before** the window opens, and again in it.

### 5.1 Before the window

- [ ] Pull the current records: port assignments, rack elevation, cable schedule
      (project 04)
- [ ] Confirm the device is reachable and the port state matches expectation:

      ```bash
      cd ../02-network-automation
      python3 scripts/collect_configs.py -i inventory/lab.yaml --pattern plu-idf2-sw01
      ```

      ```
      show interface Te1/1/1 status
      show interface Te1/1/1 description
      show cdp neighbors Te1/1/1 detail
      show mac address-table interface Te1/1/1
      ```

- [ ] **Capture the "before" state** — every command output you will want to
      compare against afterwards. This is the only chance to get it.
- [ ] Confirm the port description matches the labeling standard and says what
      you think this port is. If it does not, resolve that **before** the window,
      not during it.
- [ ] Confirm redundancy: if this link is one member of a bundle, will the
      service survive losing it? If not, the work is service-affecting and needs
      approval.

### 5.2 In the window, by the technician

The technician reads back before touching anything:

1. **Rack:** read the rack label aloud or send a photo.
2. **Device:** read the serial from the pull-tab. **Must match the request.**
3. **Port:** read the cable label at the port. **Must match the request.**
4. **Photograph** the front of the device with the target port visible, before
   any change.

**If any read-back does not match, stop.** Do not adjust the request to fit what
was found. Call the escalation contact and let the requester decide.

This is the single highest-value control in the whole procedure, it costs about
90 seconds, and it is the one that gets skipped when the window is tight. It is
also only possible because the labels exist — which is what makes project 04's
labeling standard an operational control rather than paperwork.

---

## 6. Phase 3 — Execute

### 6.1 Rules

1. **Do exactly what is written.** Nothing more. If step 4 turns out to be
   unnecessary, that is a call for the requester, not the technician.
2. **One step at a time**, confirming the expected result before moving on.
3. **Photograph before and after** any physical change.
4. **Do not tidy.** A cable that looks wrong may be load-bearing. Note it;
   do not fix it.
5. **Do not test by unplugging something else.** Ever.
6. **Stop conditions** — call, do not improvise:
   - The target does not match the request
   - A step's expected result does not happen
   - Something unexpected is found (a second cable in the port, a device that is
     not in the elevation, a PSU already showing a fault)
   - Anything outside the request is disturbed
   - The window expires with work incomplete

### 6.2 If a step fails

1. **Stop.** Do not continue to the next step.
2. Photograph the current state.
3. Call the escalation contact.
4. Do not roll back on your own initiative — the requester may want the current
   state preserved for diagnosis. Rolling back destroys the evidence.

The requester decides: continue, roll back, or leave as-is and reconvene.

---

## 7. Phase 4 — Confirm

Not finished when the technician says it is done. Finished when the result is
verified **and recorded**.

### 7.1 Technical verification, by the requester

- [ ] Link state, from the device — not from a photograph of an LED
- [ ] Neighbour discovery shows the expected far end
- [ ] Traffic is passing: counters incrementing, errors not
- [ ] Monitoring is green (project 03) and any silence has been removed
- [ ] Compliance check passes if the change touched configuration (project 02)
- [ ] Redundancy restored — both members of a bundle up, both PSUs live

```bash
show interface Te1/1/2 status
show interface Te1/1/2 counters errors
show cdp neighbors Te1/1/2 detail
show etherchannel summary
```

### 7.2 Do not close on a green LED

A link light means a physical connection negotiated. It does not mean the right
port, the right VLAN, the right far end, or that traffic is passing. Verify from
the device, over the network, from where you are — and remember that a
transport failure can leave the light on and the circuit dead (project 06,
test F4).

### 7.3 Records — the step everyone skips

- [ ] Port assignment record updated (project 04) — including `last_verified`
- [ ] Cable schedule updated if a cable moved or was added
- [ ] Rack elevation updated if anything moved RU
- [ ] Photos attached to the ticket
- [ ] Interface descriptions updated to match reality
- [ ] Ticket closed **with the actual outcome**, not "done"

An undocumented change is a change that will confuse somebody in six months, and
that somebody is usually you. If the records are not updated, the work is not
finished — it is just no longer visible.

---

## 8. Communication

| When | Who | What |
|---|---|---|
| Request submitted | Requester → facility | The intake form, complete |
| 24 h before | Requester → stakeholders | Reminder, with the impact statement |
| Window opens | Technician → requester | "On site, at the rack" |
| Before touching | Technician → requester | Read-back and photo |
| Each step | Technician → requester | "Step N done, observed X" |
| Anything unexpected | Technician → escalation | **Immediately.** Stop first. |
| Work complete | Technician → requester | Final photos, summary |
| Verified | Requester → stakeholders | Confirmation, or rollback notice |

**Keep the channel open for the whole window.** A technician who has to compose
an email and wait will guess instead, and they will guess reasonably, and it will
still be wrong.

Prefer a live voice or chat channel over email during the window. Email is for
the record; the record is not what stops a mistake in progress.

---

## 9. Time and cost

Remote hands is usually billed in 15- or 30-minute increments with a minimum, and
"technician waiting for clarification" is billable time. That is an argument for
writing the request properly, not for skipping the read-back.

Realistic budgets:

| Work | Time |
|---|---|
| Single cable move, well documented | 15–30 min |
| Optic replacement | 30 min |
| New device install, racked and cabled | 1–2 h |
| Decommission and removal | 1–2 h |
| Anything where the documentation turns out to be wrong | 2 h+, and a new ticket |

That last row is the real cost of bad records, and it is why the audit work in
project 04 pays for itself.

---

## 10. Anti-patterns

Each of these has caused a real outage somewhere. They are listed because they
all sound reasonable in the moment.

| Anti-pattern | Why it fails |
|---|---|
| "Just reboot the switch in IDF2" | There are two. Both are in IDF2. |
| "The port should be obvious" | It is obvious to you. You have the diagram. |
| "While you are there, could you also..." | Unscoped work with no change record, no rollback, and no verification |
| Identifying a device by position only | Racks get renumbered; devices get swapped |
| Skipping the read-back to save time | The 90 seconds you save is the control that prevents the outage |
| Closing on a photo of a green LED | A link light is not a service |
| Not updating the records afterwards | The next request will be written against a document that is now wrong |
| No named escalation contact | The technician will guess. Reasonably. Wrongly. |
| Approving your own service-affecting change | The reason four eyes exist |
| "It is only a patch cord" | The most common cause of remote-hands outages |

---

## 11. Related documents

| Document | Purpose |
|---|---|
| `docs/DECOMMISSION-SOP.md` | Removal work, which has its own failure modes |
| `docs/EXAMPLE-WALKTHROUGH.md` | A complete worked request, including the part that goes wrong |
| `forms/01-intake-form.md` | The request form |
| `forms/02-work-authorization.md` | Approval for service-affecting work |
| `forms/03-technician-checklist.md` | What the technician carries to the rack |
| `forms/04-completion-report.md` | Closing the loop |
| `04-cabling-documentation/standards/LABELING-STANDARD.md` | The identifiers this whole procedure depends on |

---

## Revision history

| Version | Date | Change |
|---|---|---|
| 1.0 | 2025-11-03 | Initial |
| 1.1 | 2026-02-18 | Added mandatory serial-number read-back after an incident where a technician worked on the correct RU in the wrong rack |
| 1.2 | 2026-07-22 | Added the "do not roll back on your own initiative" rule — a rollback during a failed step destroyed the evidence needed to diagnose it |
