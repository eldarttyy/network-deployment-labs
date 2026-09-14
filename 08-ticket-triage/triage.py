#!/usr/bin/env python3
"""Ticket triage engine.

Reads tickets, applies the policy in rules/triage.yaml, and produces a priority,
a category, a queue, tags, extracted identifiers, an SLA target, and — the part
that makes it usable — an explanation of every decision.

Two things this deliberately is not:

  * **A classifier.** It is a rules engine. The output is reproducible, arguable,
    and diffable; when it gets something wrong you can point at the line that did
    it and change that line. That property is worth more than accuracy on the
    ambiguous cases, because the ambiguous cases are where a human should be
    looking anyway.
  * **An auto-closer.** Nothing here closes, merges, or de-prioritises a human's
    judgement. It can raise a priority; it will never lower one a person set. The
    fastest way to get a triage tool switched off is to have it quietly bury
    somebody's real outage as a duplicate.

Usage
-----
    python3 triage.py --tickets samples/tickets.json
    python3 triage.py --tickets samples/tickets.json --explain TKT-1004
    python3 triage.py --tickets samples/tickets.json --format json
    python3 triage.py --tickets samples/tickets.json --queue network-oncall

    # a single ticket from the command line
    python3 triage.py --summary "IDF2-PP02-14 has no link light in room 2140"

Exit code is 1 if any P1 was produced, so this can drive a notification.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("PyYAML is required: pip install pyyaml")

HERE = Path(__file__).resolve().parent
DEFAULT_RULES = HERE / "rules" / "triage.yaml"

PRIORITY_ORDER = ["P1", "P2", "P3", "P4"]


@dataclass
class Ticket:
    id: str
    summary: str
    description: str = ""
    reporter: str = ""
    source: str = "user"          # user | monitoring | phone | walkup
    severity: str = ""            # only meaningful for source=monitoring
    created: str = ""
    priority: str = ""            # a priority a human already set, if any
    duplicate_of_recent: bool = False

    @property
    def text(self) -> str:
        return f"{self.summary}\n{self.description}"


@dataclass
class Decision:
    ticket_id: str
    summary: str
    priority: str
    category: str
    queue: str
    impact: str
    urgency: str
    tags: list[str] = field(default_factory=list)
    extracted: dict = field(default_factory=dict)
    sla: dict = field(default_factory=dict)
    reasoning: list[str] = field(default_factory=list)


def load_rules(path: Path) -> dict:
    with path.open() as fh:
        rules = yaml.safe_load(fh)
    for key in ("categories", "impact", "urgency", "priority_matrix", "queues", "sla"):
        if key not in rules:
            raise SystemExit(f"{path}: policy is missing required section {key!r}")
    return rules


def load_tickets(path: Path) -> list[Ticket]:
    data = json.loads(path.read_text())
    if isinstance(data, dict):
        data = data.get("tickets", [])
    known = set(Ticket.__dataclass_fields__)
    tickets = []
    for i, row in enumerate(data):
        unknown = set(row) - known
        if unknown:
            raise SystemExit(f"{path}: ticket {i} has unknown field(s): "
                             f"{', '.join(sorted(unknown))}")
        tickets.append(Ticket(**row))
    return tickets


# --------------------------------------------------------------------------


def _search(text: str, pattern: str, flags: str = "") -> re.Match | None:
    f = re.IGNORECASE if "i" in flags.lower() else 0
    return re.search(pattern, text, f | re.MULTILINE)


def _matches(text: str, spec: dict) -> str | None:
    """Return the pattern that matched, or None. `always: true` matches anything."""
    if spec.get("always"):
        return "(default)"
    for pattern in spec.get("any", []):
        if _search(text, pattern, "i"):
            return pattern
    return None


def extract(ticket: Ticket, rules: dict) -> dict:
    """Pull structured identifiers out of free text.

    Only works because the identifiers are standardised — see project 04. A
    ticket saying "IDF2-PP02-14 is dead" routes itself; "the internet is broken
    in my office" cannot.
    """
    found: dict[str, str] = {}
    for rule in rules.get("extract", []):
        m = _search(ticket.text, rule["pattern"], rule.get("flags", ""))
        if not m:
            continue
        value = m.group(1) if m.groups() else m.group(0)
        found.setdefault(rule["name"], value)
        for key, template in (rule.get("sets") or {}).items():
            # \1 -> \g<1> so YAML-friendly backreferences work in re.expand
            expanded = re.sub(r"\\(\d)", r"\\g<\1>", template)
            found.setdefault(key, m.expand(expanded))
    return found


def classify(ticket: Ticket, rules: dict, reasoning: list[str]) -> str:
    for rule in rules["categories"]:
        hit = _matches(ticket.text, rule["match"])
        if hit:
            if hit != "(default)":
                reasoning.append(f"category={rule['name']} — matched {hit!r}")
            else:
                reasoning.append(f"category={rule['name']} — no specific category matched")
            return rule["name"]
    return "default"


def _pick_level(ticket: Ticket, specs: list[dict], axis: str,
                reasoning: list[str]) -> str:
    """Highest-weight match wins; fall back to the level marked default."""
    best = None
    for spec in specs:
        if spec.get("default"):
            fallback = spec["level"]
            continue
        hit = _matches(ticket.text, spec.get("match", {}))
        if hit and (best is None or spec["weight"] > best[0]):
            best = (spec["weight"], spec["level"], hit)
    if best:
        reasoning.append(f"{axis}={best[1]} — matched {best[2]!r}")
        return best[1]
    reasoning.append(f"{axis}={fallback} — nothing matched, using the default")
    return fallback


def apply_overrides(ticket: Ticket, rules: dict, decision: dict,
                    reasoning: list[str]) -> None:
    for rule in rules.get("overrides", []):
        when = rule["when"]
        ok = True
        if "source" in when and ticket.source != when["source"]:
            ok = False
        if "severity" in when and ticket.severity != when["severity"]:
            ok = False
        if "matches" in when and not _search(ticket.text, when["matches"], "i"):
            ok = False
        if "reporter_in" in when:
            if ticket.reporter not in (rules.get(when["reporter_in"]) or []):
                ok = False
        if when.get("duplicate_of_recent") and not ticket.duplicate_of_recent:
            ok = False
        if not ok:
            continue

        set_ = rule["set"]
        why = " ".join((rule.get("reason") or "").split())

        if "priority" in set_:
            reasoning.append(f"override {rule['name']}: priority "
                             f"{decision['priority']} -> {set_['priority']} — {why}")
            decision["priority"] = set_["priority"]

        if "priority_floor" in set_:
            floor = set_["priority_floor"]
            if PRIORITY_ORDER.index(decision["priority"]) > PRIORITY_ORDER.index(floor):
                reasoning.append(f"override {rule['name']}: raised to {floor} — {why}")
                decision["priority"] = floor

        if "queue" in set_:
            reasoning.append(f"override {rule['name']}: queue -> {set_['queue']} — {why}")
            decision["queue"] = set_["queue"]
            # An override that names a queue has made a deliberate routing
            # decision. The blanket "all P1s go to on-call" rule below must not
            # undo it — a burning smell belongs with facilities whatever its
            # priority, and sending it to the network on-call queue instead
            # delays the person who can turn the power off.
            decision["queue_locked"] = True

        if "tags" in set_:
            for tag in set_["tags"]:
                if tag not in decision["tags"]:
                    decision["tags"].append(tag)
            reasoning.append(f"override {rule['name']}: tagged "
                             f"{', '.join(set_['tags'])} — {why}")


def compute_sla(priority: str, rules: dict, created: str) -> dict:
    spec = rules["sla"][priority]
    out = {
        "response_minutes": spec["response_minutes"],
        "resolve_hours": spec["resolve_hours"],
        "business_hours_only": spec["business_hours_only"],
    }
    if not created:
        return out
    try:
        start = datetime.fromisoformat(created.replace("Z", "+00:00"))
    except ValueError:
        return out
    out["response_due"] = (start + timedelta(minutes=spec["response_minutes"])).isoformat()
    out["resolve_due"] = (start + timedelta(hours=spec["resolve_hours"])).isoformat()
    if spec["business_hours_only"]:
        out["note"] = ("business-hours clock — the due times above are elapsed "
                       "time and need the business calendar applied")
    return out


def triage(ticket: Ticket, rules: dict) -> Decision:
    reasoning: list[str] = []

    extracted = extract(ticket, rules)
    if extracted:
        reasoning.append("extracted " + ", ".join(f"{k}={v}" for k, v in extracted.items()))

    category = classify(ticket, rules, reasoning)
    impact = _pick_level(ticket, rules["impact"], "impact", reasoning)
    urgency = _pick_level(ticket, rules["urgency"], "urgency", reasoning)

    priority = rules["priority_matrix"][impact][urgency]
    reasoning.append(f"priority={priority} — matrix[{impact}][{urgency}]")

    queue = rules["queues"].get(category, rules["queues"]["default"])
    reasoning.append(f"queue={queue} — routing for category {category}")

    decision = {"priority": priority, "queue": queue, "tags": [category],
                "queue_locked": False}
    apply_overrides(ticket, rules, decision, reasoning)

    # A human's priority is respected unless the policy raised it higher.
    if ticket.priority:
        if PRIORITY_ORDER.index(ticket.priority) < PRIORITY_ORDER.index(decision["priority"]):
            reasoning.append(
                f"a human set {ticket.priority}; keeping it. This tool never "
                f"lowers a priority a person chose — automation that quietly "
                f"de-prioritises human judgement gets switched off, deservedly")
            decision["priority"] = ticket.priority
        elif ticket.priority != decision["priority"]:
            reasoning.append(
                f"raised from the human-set {ticket.priority} to "
                f"{decision['priority']} on the evidence above")

    override_q = (rules.get("priority_queue_override") or {}).get(decision["priority"])
    if override_q and decision["queue"] != override_q and not decision["queue_locked"]:
        reasoning.append(
            f"queue -> {override_q} — every {decision['priority']} goes to the "
            f"on-call queue regardless of category")
        decision["queue"] = override_q

    return Decision(
        ticket_id=ticket.id,
        summary=ticket.summary,
        priority=decision["priority"],
        category=category,
        queue=decision["queue"],
        impact=impact,
        urgency=urgency,
        tags=decision["tags"],
        extracted=extracted,
        sla=compute_sla(decision["priority"], rules, ticket.created),
        reasoning=reasoning,
    )


# --------------------------------------------------------------------------


def print_table(decisions: list[Decision]) -> None:
    colors = {"P1": "\033[31m", "P2": "\033[33m", "P3": "\033[m", "P4": "\033[2m"}
    reset = "\033[m"
    rank = {p: i for i, p in enumerate(PRIORITY_ORDER)}
    print(f"{'PRI':<5}{'TICKET':<10}{'QUEUE':<20}{'CATEGORY':<18}SUMMARY")
    print("-" * 100)
    for d in sorted(decisions, key=lambda x: (rank[x.priority], x.ticket_id)):
        summary = d.summary if len(d.summary) <= 44 else d.summary[:41] + "..."
        print(f"{colors[d.priority]}{d.priority:<5}{reset}{d.ticket_id:<10}"
              f"{d.queue:<20}{d.category:<18}{summary}")
    print("-" * 100)
    counts = {p: sum(1 for d in decisions if d.priority == p) for p in PRIORITY_ORDER}
    print("  ".join(f"{p}: {counts[p]}" for p in PRIORITY_ORDER)
          + f"    ({len(decisions)} tickets)")


def print_explanation(d: Decision) -> None:
    dim, reset = "\033[2m", "\033[m"
    print(f"\n\033[1m{d.ticket_id}\033[m  {d.summary}")
    print(f"  priority   {d.priority}   {dim}(impact={d.impact}, urgency={d.urgency}){reset}")
    print(f"  category   {d.category}")
    print(f"  queue      {d.queue}")
    print(f"  tags       {', '.join(d.tags)}")
    if d.extracted:
        print(f"  extracted  " + ", ".join(f"{k}={v}" for k, v in d.extracted.items()))
    if d.sla:
        print(f"  SLA        respond within {d.sla['response_minutes']} min, "
              f"resolve within {d.sla['resolve_hours']} h")
        if d.sla.get("response_due"):
            print(f"             response due {d.sla['response_due']}")
    print(f"\n  {dim}why:{reset}")
    for line in d.reasoning:
        print(f"    - {line}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tickets", type=Path, help="JSON file of tickets")
    ap.add_argument("--summary", help="triage a single ticket given on the command line")
    ap.add_argument("--description", default="")
    ap.add_argument("--reporter", default="")
    ap.add_argument("--source", default="user")
    ap.add_argument("--rules", type=Path, default=DEFAULT_RULES)
    ap.add_argument("--explain", metavar="TICKET_ID",
                    help="show the full reasoning for one ticket")
    ap.add_argument("--explain-all", action="store_true")
    ap.add_argument("--queue", help="only show tickets routed to this queue")
    ap.add_argument("--priority", choices=PRIORITY_ORDER, help="filter by priority")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    args = ap.parse_args()

    rules = load_rules(args.rules)

    if args.tickets:
        tickets = load_tickets(args.tickets)
    elif args.summary:
        tickets = [Ticket(id="CLI-1", summary=args.summary,
                          description=args.description,
                          reporter=args.reporter, source=args.source)]
        args.explain_all = True
    else:
        ap.error("give either --tickets or --summary")

    decisions = [triage(t, rules) for t in tickets]

    if args.queue:
        decisions = [d for d in decisions if d.queue == args.queue]
    if args.priority:
        decisions = [d for d in decisions if d.priority == args.priority]

    if args.format == "json":
        print(json.dumps([asdict(d) for d in decisions], indent=2))
    elif args.explain:
        match = [d for d in decisions if d.ticket_id == args.explain]
        if not match:
            print(f"no such ticket: {args.explain}", file=sys.stderr)
            return 2
        print_explanation(match[0])
    elif args.explain_all:
        for d in decisions:
            print_explanation(d)
    else:
        print_table(decisions)

    return 1 if any(d.priority == "P1" for d in decisions) else 0


if __name__ == "__main__":
    sys.exit(main())
