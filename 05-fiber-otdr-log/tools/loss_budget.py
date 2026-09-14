#!/usr/bin/env python3
"""Fiber link loss budget calculator.

Does the arithmetic in docs/LOSS-BUDGET.md, and — more usefully — separates the
three numbers people confuse with each other:

    design budget      what this plant SHOULD lose, at TIA worst-case values
    expected loss      what a well-built version of this plant WOULD lose
    application limit  what the Ethernet standard ALLOWS for this PMD

A measurement that passes the application limit but blows past the design budget
is a link that works today and is telling you something is wrong. That gap is the
whole reason this is a tool and not a one-line spreadsheet formula.

Usage
-----
    # one link
    python3 tools/loss_budget.py --length-m 212 --fiber OS2 --wavelength 1310 \\
        --connectors 2 --splices 2 --application 1000BASE-LX --measured 0.74

    # a whole cable schedule
    python3 tools/loss_budget.py --links links.csv
    python3 tools/loss_budget.py --links links.csv --format json

    # what applications will this plant support?
    python3 tools/loss_budget.py --length-m 212 --fiber OS2 --connectors 2 \\
        --splices 2 --what-fits

Standard library only. Exit code is 1 if any link fails.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import dataclass, asdict
from pathlib import Path

# --------------------------------------------------------------------------
# Reference data. Sources are named because a magic number in a budget
# calculator is worthless — you cannot check it, so you cannot trust it.

# TIA-568.3-D maximum attenuation, dB/km, by (fiber, wavelength nm).
# "Maximum" is what you design against: prove the worst case works.
TIA_MAX_ATTENUATION = {
    ("OS1", 1310): 1.0, ("OS1", 1550): 1.0,
    ("OS2", 1310): 1.0, ("OS2", 1550): 1.0,
    ("OS2-OSP", 1310): 0.5, ("OS2-OSP", 1550): 0.5,
    ("OM3", 850): 3.5, ("OM3", 1300): 1.5,
    ("OM4", 850): 3.5, ("OM4", 1300): 1.5,
    ("OM5", 850): 3.5, ("OM5", 1300): 1.5,
}

# Typical real-world attenuation. Use for "is this measurement suspicious?",
# never for design.
TYPICAL_ATTENUATION = {
    ("OS1", 1310): 0.35, ("OS1", 1550): 0.22,
    ("OS2", 1310): 0.35, ("OS2", 1550): 0.22,
    ("OS2-OSP", 1310): 0.35, ("OS2-OSP", 1550): 0.22,
    ("OM3", 850): 2.5, ("OM3", 1300): 0.8,
    ("OM4", 850): 2.5, ("OM4", 1300): 0.8,
    ("OM5", 850): 2.5, ("OM5", 1300): 0.8,
}

TIA_MAX_CONNECTOR = 0.75      # dB per MATED PAIR, not per connector end
TIA_MAX_SPLICE = 0.30         # dB, fusion or mechanical
TYPICAL_CONNECTOR = 0.25
TYPICAL_FUSION_SPLICE = 0.08

# IEEE 802.3 maximum channel insertion loss, dB, per (application, fiber).
# Always confirm against the transceiver datasheet before committing to a design.
APPLICATIONS = {
    ("1000BASE-SX", "OM3"): (2.6, 300),
    ("1000BASE-SX", "OM4"): (2.6, 400),
    ("1000BASE-LX", "OS2"): (4.5, 5000),
    ("1000BASE-LX", "OM3"): (2.4, 550),
    ("10GBASE-SR", "OM3"): (2.6, 300),
    ("10GBASE-SR", "OM4"): (2.9, 400),
    ("10GBASE-LR", "OS2"): (6.2, 10000),
    ("25GBASE-SR", "OM4"): (1.9, 100),
    ("40GBASE-SR4", "OM4"): (1.5, 150),
    ("40GBASE-LR4", "OS2"): (6.7, 10000),
    ("100GBASE-SR4", "OM4"): (1.5, 150),
    ("100GBASE-LR4", "OS2"): (6.3, 10000),
}

DEFAULT_WAVELENGTH = {"OS1": 1310, "OS2": 1310, "OS2-OSP": 1310,
                      "OM3": 850, "OM4": 850, "OM5": 850}

# Recommended margin on a new install. Fiber plant degrades: every unplug is a
# chance to contaminate, and a repair adds splices that were not in the design.
RECOMMENDED_MARGIN_DB = 3.0


@dataclass
class Link:
    name: str
    length_m: float
    fiber: str
    wavelength: int
    connectors: int          # mated pairs
    splices: int
    application: str = ""
    measured_db: float | None = None

    def base_fiber(self) -> str:
        """OS2-OSP is OS2 glass in an outside-plant sheath, for application lookup."""
        return self.fiber.replace("-OSP", "")


@dataclass
class Result:
    name: str
    design_budget_db: float
    expected_db: float
    application: str
    application_limit_db: float | None
    application_max_m: int | None
    measured_db: float | None
    margin_db: float | None
    verdict: str
    notes: list[str]


def compute(link: Link) -> Result:
    notes: list[str] = []
    key = (link.fiber, link.wavelength)

    if key not in TIA_MAX_ATTENUATION:
        raise ValueError(
            f"{link.name}: no attenuation figure for {link.fiber} at "
            f"{link.wavelength} nm. Known: "
            + ", ".join(f"{f}@{w}" for f, w in sorted(TIA_MAX_ATTENUATION))
        )

    km = link.length_m / 1000.0
    design = (km * TIA_MAX_ATTENUATION[key]
              + link.connectors * TIA_MAX_CONNECTOR
              + link.splices * TIA_MAX_SPLICE)
    expected = (km * TYPICAL_ATTENUATION[key]
                + link.connectors * TYPICAL_CONNECTOR
                + link.splices * TYPICAL_FUSION_SPLICE)

    limit: float | None = None
    max_m: int | None = None
    if link.application:
        app_key = (link.application, link.base_fiber())
        if app_key not in APPLICATIONS:
            raise ValueError(
                f"{link.name}: {link.application} is not defined over "
                f"{link.base_fiber()}. Known combinations: "
                + ", ".join(f"{a} over {f}" for a, f in sorted(APPLICATIONS))
            )
        limit, max_m = APPLICATIONS[app_key]
        if link.length_m > max_m:
            notes.append(
                f"length {link.length_m:.0f} m exceeds the {link.application} "
                f"reach of {max_m} m — the loss budget is not the binding "
                f"constraint here, dispersion is")

    verdict = "unknown"
    margin: float | None = None

    if limit is not None:
        if design > limit:
            notes.append(
                f"design budget {design:.2f} dB exceeds the {link.application} "
                f"limit of {limit:.2f} dB — at TIA worst-case values this plant "
                f"is not guaranteed to work. Reduce connector pairs or splices, "
                f"or specify better components.")

    if link.measured_db is not None:
        if limit is not None:
            margin = limit - link.measured_db
            verdict = "PASS" if link.measured_db <= limit else "FAIL"
            if verdict == "PASS" and margin < RECOMMENDED_MARGIN_DB and limit >= RECOMMENDED_MARGIN_DB:
                notes.append(
                    f"margin {margin:.2f} dB is under the recommended "
                    f"{RECOMMENDED_MARGIN_DB:.1f} dB. Passing today; fiber plant "
                    f"only gets worse.")
        else:
            verdict = "no application specified"

        if link.measured_db > design:
            notes.append(
                f"measured {link.measured_db:.2f} dB exceeds even the TIA "
                f"worst-case design budget of {design:.2f} dB — something is "
                f"wrong with the plant. Inspect and clean before accepting.")
        elif link.measured_db > expected * 2 and link.measured_db - expected > 0.3:
            notes.append(
                f"measured {link.measured_db:.2f} dB is well above the "
                f"{expected:.2f} dB a well-built link would show. Most likely "
                f"contamination on a connector — clean and re-measure.")

    return Result(
        name=link.name,
        design_budget_db=round(design, 3),
        expected_db=round(expected, 3),
        application=link.application,
        application_limit_db=limit,
        application_max_m=max_m,
        measured_db=link.measured_db,
        margin_db=round(margin, 3) if margin is not None else None,
        verdict=verdict,
        notes=notes,
    )


def what_fits(link: Link) -> list[tuple[str, float, bool, str]]:
    """Which applications this plant can carry, at TIA worst-case values."""
    out = []
    for (app, fiber), (limit, max_m) in sorted(APPLICATIONS.items()):
        if fiber != link.base_fiber():
            continue
        design = compute(Link(**{**asdict(link), "application": ""})).design_budget_db
        ok = design <= limit and link.length_m <= max_m
        why = ""
        if design > limit:
            why = f"needs {design:.2f} dB, allows {limit:.2f} dB"
        elif link.length_m > max_m:
            why = f"length {link.length_m:.0f} m exceeds {max_m} m reach"
        out.append((app, limit, ok, why))
    return out


# --------------------------------------------------------------------------


def load_links(path: Path) -> list[Link]:
    """Read links from CSV. Columns match the header in the sample files."""
    links = []
    with path.open(newline="") as fh:
        rows = [ln for ln in fh if not ln.lstrip().startswith("#")]
    for i, row in enumerate(csv.DictReader(rows), start=2):
        try:
            measured = row.get("measured_db", "").strip()
            links.append(Link(
                name=row["name"].strip(),
                length_m=float(row["length_m"]),
                fiber=row["fiber"].strip(),
                wavelength=int(row.get("wavelength") or DEFAULT_WAVELENGTH[row["fiber"].strip()]),
                connectors=int(row["connectors"]),
                splices=int(row["splices"]),
                application=row.get("application", "").strip(),
                measured_db=float(measured) if measured else None,
            ))
        except (KeyError, ValueError) as exc:
            raise SystemExit(f"{path}:{i}: {exc}")
    return links


def print_result(r: Result) -> None:
    green, red, yellow, dim, reset = "\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[m"
    color = {"PASS": green, "FAIL": red}.get(r.verdict, yellow)

    def line(label: str, value: float, suffix: str = "") -> None:
        print(f"  {label:<32}{value:6.2f} dB{suffix}")

    print(f"\n\033[1m{r.name}\033[m")
    line("design budget (TIA worst case)", r.design_budget_db)
    line("expected (typical components)", r.expected_db)
    if r.application_limit_db is not None:
        line(f"{r.application} limit", r.application_limit_db,
             f"   {dim}(reach {r.application_max_m} m){reset}")
    if r.measured_db is not None:
        line("measured", r.measured_db)
    if r.margin_db is not None:
        line("margin", r.margin_db)
    if r.verdict != "unknown":
        print(f"  {'verdict':<32}{color}{r.verdict}{reset}")
    for note in r.notes:
        print(f"  {yellow}!{reset} {note}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--links", type=Path, help="CSV of links to evaluate")
    ap.add_argument("--name", default="link")
    ap.add_argument("--length-m", type=float)
    ap.add_argument("--fiber", choices=sorted({f for f, _ in TIA_MAX_ATTENUATION}))
    ap.add_argument("--wavelength", type=int)
    ap.add_argument("--connectors", type=int, default=2,
                    help="MATED PAIRS, not connector ends (default 2)")
    ap.add_argument("--splices", type=int, default=0)
    ap.add_argument("--application", default="",
                    choices=[""] + sorted({a for a, _ in APPLICATIONS}))
    ap.add_argument("--measured", type=float, help="measured insertion loss, dB")
    ap.add_argument("--what-fits", action="store_true",
                    help="list the applications this plant can carry")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    args = ap.parse_args()

    if args.links:
        links = load_links(args.links)
    else:
        if args.length_m is None or not args.fiber:
            ap.error("give either --links, or --length-m and --fiber")
        links = [Link(
            name=args.name,
            length_m=args.length_m,
            fiber=args.fiber,
            wavelength=args.wavelength or DEFAULT_WAVELENGTH[args.fiber],
            connectors=args.connectors,
            splices=args.splices,
            application=args.application,
            measured_db=args.measured,
        )]

    if args.what_fits:
        for link in links:
            print(f"\n\033[1m{link.name}\033[m — {link.length_m:.0f} m {link.fiber}, "
                  f"{link.connectors} mated pair(s), {link.splices} splice(s)")
            for app, limit, ok, why in what_fits(link):
                mark = "\033[32m yes\033[m" if ok else "\033[31m  no\033[m"
                print(f"  {mark}  {app:<16} limit {limit:.2f} dB  {why}")
        return 0

    try:
        results = [compute(link) for link in links]
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2

    if args.format == "json":
        print(json.dumps([asdict(r) for r in results], indent=2))
    else:
        for r in results:
            print_result(r)
        failed = [r for r in results if r.verdict == "FAIL"]
        print("\n" + "=" * 60)
        print(f"{len(results)} link(s), {len(failed)} failed")

    return 1 if any(r.verdict == "FAIL" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
