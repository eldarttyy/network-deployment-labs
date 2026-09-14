#!/usr/bin/env python3
"""PoE power budget calculator.

Answers the question that gets asked after the phones are already on the truck:
*will this switch actually power everything we are about to plug into it?*

The trap this tool exists for: a switch allocates power **by class**, not by
measured draw. Plug 24 class-4 access points into a C9300-48P with a single
715 W supply and the switch reserves 30 W each — 720 W against a 437 W budget.
The first 14 come up. The 15th does not, and on many platforms the switch does
not announce that loudly; it denies power to the lowest-priority port and logs
it. Somebody finds a dead AP the next morning.

`show power inline` will show a few hundred watts of headroom the whole time,
because measured draw is roughly half of allocated. That gap is the bug.

Usage
-----
    # plan a deployment
    python3 poe_budget.py --plan data/plu-idf1-plan.csv

    # ...and check what happens if a power supply fails
    python3 poe_budget.py --plan data/plu-idf1-plan.csv --check-redundancy

    # compare the plan against what a switch is really doing
    python3 poe_budget.py --plan data/plu-idf1-plan.csv \\
        --show-power-inline ../02-network-automation/mock_devices/_default/show_power_inline.txt

    # quick one-off, no plan file
    python3 poe_budget.py --switch C9300-48P --psu PWR-C1-715WAC --psu-count 1 \\
        --device 'AIR-AP2802I:24' --device 'IP Phone 8841:12'

    # machine-readable
    python3 poe_budget.py --plan data/plu-idf1-plan.csv --format json

Standard library only. Exit code 1 if any switch fails its budget.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"

# Fraction of the budget above which the deployment is flagged. Not a hard
# limit — the switch will happily allocate to 100% — but a switch with no
# headroom cannot take the AP that somebody adds in six months without asking,
# and somebody always does.
HEADROOM_WARN = 0.85
HEADROOM_FAIL = 1.00


@dataclass
class DeviceType:
    name: str
    standard: str
    poe_class: int
    pse_allocated_w: float
    pd_max_w: float
    typical_draw_w: float
    notes: str = ""


@dataclass
class SwitchModel:
    model: str
    psu_model: str
    psu_count: int
    psu_mode: str
    poe_available_w: float
    poe_ports: int
    max_class: int
    notes: str = ""

    @property
    def key(self) -> tuple:
        return (self.model, self.psu_model, self.psu_count, self.psu_mode)


@dataclass
class PlannedLoad:
    device_type: str
    count: int
    notes: str = ""


@dataclass
class SwitchPlan:
    switch: str
    model: SwitchModel
    loads: list[PlannedLoad] = field(default_factory=list)


@dataclass
class Analysis:
    switch: str
    model: str
    psu: str
    psu_mode: str
    available_w: float
    allocated_w: float
    typical_draw_w: float
    ports_used: int
    ports_available: int
    utilization: float
    headroom_w: float
    spare_class4_ports: int
    verdict: str
    findings: list[str] = field(default_factory=list)
    by_class: dict = field(default_factory=dict)


# --------------------------------------------------------------------------
# loading


def _rows(path: Path):
    with path.open(newline="") as fh:
        lines = [ln for ln in fh if not ln.lstrip().startswith("#")]
    return list(csv.DictReader(lines))


def load_device_types(path: Path | None = None) -> dict[str, DeviceType]:
    path = path or DATA_DIR / "device-classes.csv"
    out = {}
    for row in _rows(path):
        out[row["device_type"]] = DeviceType(
            name=row["device_type"],
            standard=row["standard"],
            poe_class=int(row["class"]),
            pse_allocated_w=float(row["pse_allocated_w"]),
            pd_max_w=float(row["pd_max_w"]),
            typical_draw_w=float(row["typical_draw_w"]),
            notes=row.get("notes", ""),
        )
    return out


def load_switch_models(path: Path | None = None) -> dict[tuple, SwitchModel]:
    path = path or DATA_DIR / "switch-models.csv"
    out = {}
    for row in _rows(path):
        model = SwitchModel(
            model=row["model"],
            psu_model=row["psu_model"],
            psu_count=int(row["psu_count"]),
            psu_mode=row["psu_mode"],
            poe_available_w=float(row["poe_available_w"]),
            poe_ports=int(row["poe_ports"]),
            max_class=int(row["max_class"]),
            notes=row.get("notes", ""),
        )
        out[model.key] = model
    return out


def load_plan(path: Path, models: dict[tuple, SwitchModel]) -> list[SwitchPlan]:
    plans: dict[str, SwitchPlan] = {}
    for i, row in enumerate(_rows(path), start=2):
        key = (row["model"].strip(), row["psu_model"].strip(),
               int(row["psu_count"]), row["psu_mode"].strip())
        if key not in models:
            raise SystemExit(
                f"{path}:{i}: no entry in switch-models.csv for "
                f"{key[0]} with {key[2]}x {key[1]} in {key[3]} mode")
        plan = plans.setdefault(row["switch"].strip(),
                                SwitchPlan(row["switch"].strip(), models[key]))
        if plan.model.key != key:
            raise SystemExit(
                f"{path}:{i}: {row['switch']} is described with two different "
                f"power configurations")
        plan.loads.append(PlannedLoad(row["device_type"].strip(),
                                      int(row["count"]),
                                      row.get("notes", "")))
    return list(plans.values())


# --------------------------------------------------------------------------
# analysis


def analyse(plan: SwitchPlan, types: dict[str, DeviceType]) -> Analysis:
    model = plan.model
    allocated = typical = 0.0
    ports = 0
    by_class: dict[int, dict] = {}
    findings: list[str] = []

    for load in plan.loads:
        if load.device_type not in types:
            raise SystemExit(f"{plan.switch}: unknown device type "
                             f"{load.device_type!r}. Add it to device-classes.csv.")
        dt = types[load.device_type]

        if dt.poe_class > model.max_class:
            findings.append(
                f"{load.count}x {dt.name} is class {dt.poe_class}, but "
                f"{model.model} supports only up to class {model.max_class}. "
                f"These devices will either not power up or will run degraded — "
                f"an 802.3bt AP on an 802.3at port typically disables radios or "
                f"drops to 1 Gb, which looks like a wireless problem, not a "
                f"power one.")

        allocated += dt.pse_allocated_w * load.count
        typical += dt.typical_draw_w * load.count
        ports += load.count

        bucket = by_class.setdefault(dt.poe_class, {"count": 0, "allocated_w": 0.0})
        bucket["count"] += load.count
        bucket["allocated_w"] += dt.pse_allocated_w * load.count

    utilization = allocated / model.poe_available_w if model.poe_available_w else 0.0
    headroom = model.poe_available_w - allocated

    if ports > model.poe_ports:
        findings.append(
            f"{ports} powered devices planned but {model.model} has only "
            f"{model.poe_ports} PoE ports")

    if utilization >= HEADROOM_FAIL:
        verdict = "FAIL"
        over = allocated - model.poe_available_w
        findings.append(
            f"over budget by {over:.0f} W. The switch will power devices until "
            f"the budget is exhausted and then deny the rest — usually the "
            f"lowest-priority port, quietly, with only a log message. Expect "
            f"someone to find a dead device the next morning.")
    elif utilization >= HEADROOM_WARN:
        verdict = "TIGHT"
        findings.append(
            f"{utilization:.0%} of the budget allocated. It fits, and there is "
            f"no room for the AP somebody adds in six months without asking.")
    else:
        verdict = "PASS"

    if typical > 0 and allocated > 0:
        gap = allocated - typical
        if gap > model.poe_available_w * 0.20:
            findings.append(
                f"allocated {allocated:.0f} W vs typical draw {typical:.0f} W — "
                f"a {gap:.0f} W gap. `show power inline` will report roughly "
                f"{typical:.0f} W used and look like it has room. It does not: "
                f"the budget is allocated, not measured. Configure LLDP power "
                f"negotiation to reclaim most of this gap.")

    spare_class4 = max(0, int(headroom // 30.0))

    return Analysis(
        switch=plan.switch,
        model=model.model,
        psu=f"{model.psu_count}x {model.psu_model}",
        psu_mode=model.psu_mode,
        available_w=model.poe_available_w,
        allocated_w=round(allocated, 1),
        typical_draw_w=round(typical, 1),
        ports_used=ports,
        ports_available=model.poe_ports,
        utilization=round(utilization, 4),
        headroom_w=round(headroom, 1),
        spare_class4_ports=spare_class4,
        verdict=verdict,
        findings=findings,
        by_class={str(k): v for k, v in sorted(by_class.items())},
    )


def check_redundancy(plan: SwitchPlan, types: dict[str, DeviceType],
                     models: dict[tuple, SwitchModel]) -> str | None:
    """What happens to this load if one power supply fails?

    A switch in `combined` mode is using both supplies to reach its budget. Lose
    one and the budget halves while the load does not — the switch starts
    shedding ports. That is a redundancy configuration that makes a PSU failure
    *worse* than having one supply, and it is chosen by accident more often than
    on purpose.
    """
    model = plan.model
    if model.psu_count < 2:
        return (f"single power supply. A PSU failure takes every powered device "
                f"on this switch down, and there is no warning beforehand.")

    if model.psu_mode != "combined":
        return None

    single = models.get((model.model, model.psu_model, 1, "single"))
    if single is None:
        return (f"combined mode with no single-supply figure available — "
                f"cannot evaluate the PSU-failure case. Add the row to "
                f"switch-models.csv.")

    allocated = sum(types[l.device_type].pse_allocated_w * l.count
                    for l in plan.loads)
    if allocated <= single.poe_available_w:
        return None

    shed = allocated - single.poe_available_w
    return (f"combined mode: budget {model.poe_available_w:.0f} W depends on both "
            f"supplies. Lose one and it drops to {single.poe_available_w:.0f} W, "
            f"{shed:.0f} W below the {allocated:.0f} W allocated — the switch "
            f"will shed roughly {int(shed // 30) or 1} class-4 port(s). Switch to "
            f"redundant mode, or size for the single-supply budget.")


# --------------------------------------------------------------------------
# live comparison


def parse_show_power_inline(text: str) -> dict:
    """Parse `show power inline` — the module summary and the per-port table."""
    result = {"available_w": None, "used_w": None, "remaining_w": None, "ports": {}}

    m = re.search(r"^\s*\d+\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*$", text, re.MULTILINE)
    if m:
        result["available_w"] = float(m.group(1))
        result["used_w"] = float(m.group(2))
        result["remaining_w"] = float(m.group(3))

    for line in text.splitlines():
        m = re.match(r"^(\S+\d+/\d+/\d+)\s+(\S+)\s+(\S+)\s+([\d.]+)\s+(.*)$", line)
        if not m:
            continue
        iface, admin, oper, watts, rest = m.groups()
        parts = rest.rsplit(None, 2)
        device = parts[0].strip() if len(parts) == 3 else rest.strip()
        result["ports"][iface] = {
            "admin": admin, "oper": oper,
            "power_w": float(watts), "device": device,
        }
    return result


def compare_to_live(analysis: Analysis, live: dict) -> list[str]:
    notes = []
    if live["available_w"] is not None:
        if abs(live["available_w"] - analysis.available_w) > 1.0:
            notes.append(
                f"the switch reports {live['available_w']:.0f} W available, the "
                f"plan assumed {analysis.available_w:.0f} W. The installed power "
                f"supplies are not what the plan says — check before you order "
                f"anything based on this.")
    if live["used_w"] is not None:
        notes.append(
            f"measured draw {live['used_w']:.1f} W vs planned typical "
            f"{analysis.typical_draw_w:.1f} W vs allocated "
            f"{analysis.allocated_w:.1f} W.")

    powered = [p for p in live["ports"].values() if p["oper"] == "on"]
    if powered and analysis.ports_used and len(powered) != analysis.ports_used:
        notes.append(
            f"{len(powered)} port(s) drawing power, {analysis.ports_used} "
            f"planned. Undocumented devices are the usual cause — see project "
            f"04's audit procedure.")

    denied = [i for i, p in live["ports"].items()
              if p["oper"] in ("off", "deny", "err-disable") and p["device"] not in ("n/a", "")]
    if denied:
        notes.append(
            f"port(s) with a device attached but no power: {', '.join(sorted(denied))}. "
            f"This is what running out of budget looks like from the CLI.")
    return notes


# --------------------------------------------------------------------------
# output


def print_analysis(a: Analysis, redundancy: str | None, live_notes: list[str]) -> None:
    green, red, yellow, dim, reset = "\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[m"
    color = {"PASS": green, "TIGHT": yellow, "FAIL": red}[a.verdict]

    print(f"\n\033[1m{a.switch}\033[m  {dim}{a.model} · {a.psu} · {a.psu_mode}{reset}")
    print(f"  {'PoE budget available':<28}{a.available_w:7.0f} W")
    print(f"  {'allocated by class':<28}{a.allocated_w:7.0f} W   "
          f"{dim}<- this is what fills the budget{reset}")
    print(f"  {'expected typical draw':<28}{a.typical_draw_w:7.0f} W   "
          f"{dim}<- this is what show power inline reports{reset}")
    print(f"  {'headroom':<28}{a.headroom_w:7.0f} W   "
          f"{dim}({a.spare_class4_ports} more class-4 device(s)){reset}")
    print(f"  {'utilization':<28}{a.utilization:6.0%}")
    print(f"  {'ports':<28}{a.ports_used:7d} of {a.ports_available}")
    print(f"  {'verdict':<28}{color}{a.verdict}{reset}")

    if a.by_class:
        print(f"  {dim}by class:{reset}")
        for cls, b in a.by_class.items():
            print(f"    {dim}class {cls}: {b['count']:3d} device(s), "
                  f"{b['allocated_w']:6.0f} W allocated{reset}")

    for f in a.findings:
        print(f"  {yellow}!{reset} {f}")
    if redundancy:
        print(f"  {red}!{reset} redundancy: {redundancy}")
    for n in live_notes:
        print(f"  {dim}live:{reset} {n}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", type=Path, help="deployment plan CSV")
    ap.add_argument("--switch", help="switch model, for a one-off calculation")
    ap.add_argument("--psu", help="power supply model")
    ap.add_argument("--psu-count", type=int, default=1)
    ap.add_argument("--psu-mode", default="single",
                    choices=["single", "redundant", "combined"])
    ap.add_argument("--device", action="append", default=[],
                    metavar="TYPE:COUNT", help="repeatable, e.g. 'AIR-AP2802I:24'")
    ap.add_argument("--check-redundancy", action="store_true",
                    help="evaluate the single-PSU-failure case")
    ap.add_argument("--show-power-inline", type=Path,
                    help="compare the plan against captured 'show power inline'")
    ap.add_argument("--device-classes", type=Path)
    ap.add_argument("--switch-models", type=Path)
    ap.add_argument("--format", choices=["text", "json"], default="text")
    args = ap.parse_args()

    types = load_device_types(args.device_classes)
    models = load_switch_models(args.switch_models)

    if args.plan:
        plans = load_plan(args.plan, models)
    elif args.switch:
        key = (args.switch, args.psu, args.psu_count, args.psu_mode)
        if key not in models:
            print(f"no entry in switch-models.csv for {args.psu_count}x {args.psu} "
                  f"in {args.psu_mode} mode on a {args.switch}", file=sys.stderr)
            return 2
        loads = []
        for spec in args.device:
            name, _, count = spec.rpartition(":")
            if not name or not count.isdigit():
                print(f"--device expects TYPE:COUNT, got {spec!r}", file=sys.stderr)
                return 2
            loads.append(PlannedLoad(name, int(count)))
        plans = [SwitchPlan(args.switch, models[key], loads)]
    else:
        ap.error("give either --plan or --switch")

    live = None
    if args.show_power_inline:
        live = parse_show_power_inline(args.show_power_inline.read_text())

    results = []
    for plan in plans:
        a = analyse(plan, types)
        redundancy = check_redundancy(plan, types, models) if args.check_redundancy else None
        live_notes = compare_to_live(a, live) if live else []
        results.append((a, redundancy, live_notes))

    if args.format == "json":
        print(json.dumps([{**asdict(a), "redundancy": r, "live": n}
                          for a, r, n in results], indent=2))
    else:
        for a, r, n in results:
            print_analysis(a, r, n)
        print("\n" + "=" * 62)
        counts = {v: sum(1 for a, _, _ in results if a.verdict == v)
                  for v in ("PASS", "TIGHT", "FAIL")}
        print(f"{len(results)} switch(es): {counts['PASS']} pass, "
              f"{counts['TIGHT']} tight, {counts['FAIL']} over budget")

    return 1 if any(a.verdict == "FAIL" for a, _, _ in results) else 0


if __name__ == "__main__":
    sys.exit(main())
