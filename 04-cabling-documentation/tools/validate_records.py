#!/usr/bin/env python3
"""Validate cabling records against the labeling standard and the live config.

Documentation rots. The only documentation that stays correct is documentation
something checks, so this is the check:

  1. **Format.** Every identifier conforms to
     `standards/LABELING-STANDARD.md` section 2.
  2. **Internal consistency.** outlet_id equals space-panel-port; no duplicate
     panel ports; no two records claiming the same switch port.
  3. **Reconciliation.** Every record matches a real interface on the device,
     and every configured interface has a record. This is where audit findings
     come from — see `standards/SITE-AUDIT-PROCEDURE.md` step 4.

Pure standard library. It parses an IOS running-config directly rather than
importing project 02's netlib, so it runs anywhere the CSV does.

Usage
-----
    # format and internal consistency only
    python3 tools/validate_records.py --records samples/plu-idf1-port-assignments.csv

    # plus reconciliation against a collected config
    python3 tools/validate_records.py \
        --records samples/plu-idf1-port-assignments.csv \
        --config ../02-network-automation/mock_devices/_default/show_running_config.txt

    # every record file, CI style
    python3 tools/validate_records.py --records 'samples/*port-assignments.csv' --quiet

Exit codes: 0 clean, 1 findings at or above --fail-on, 2 usage error.
"""

from __future__ import annotations

import argparse
import csv
import glob
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

# --- the labeling standard, as regexes ------------------------------------
# Keep these in step with standards/LABELING-STANDARD.md section 2. If you
# change one, change the other in the same commit.
RE_SITE = re.compile(r"^[A-Z]{3,4}$")
RE_SPACE = re.compile(r"^(MDF|IDF\d+[A-Z]?)$")
RE_RACK = re.compile(r"^R\d{2}$")
RE_EQUIP = re.compile(r"^(SW|RT|FW|PP|FP|PD|UP|SV|CM)\d{2}$")
RE_PORT = re.compile(r"^\d{2,3}$")
RE_OUTLET = re.compile(r"^(MDF|IDF\d+[A-Z]?)-(PP|FP)\d{2}-\d{2,3}$")
RE_IFACE = re.compile(r"^[A-Z][A-Za-z]+\d+(/\d+)*$")

VALID_ROLES = {"UPLINK", "TRUNK", "AP", "PHONE", "USER", "SRV", "MGMT", "SPARE", "RSVD"}
VALID_STATUS = {"in-service", "spare", "reserved", "decommissioned", "unknown"}
VALID_MEDIA = {"CAT6", "CAT6A", "CAT5E", "OM3", "OM4", "OS1", "OS2"}
RE_DESCRIPTION = re.compile(rf"^({'|'.join(sorted(VALID_ROLES))}):\S+")

SEVERITIES = ["info", "warning", "error"]


@dataclass
class Finding:
    severity: str
    where: str
    message: str
    hint: str = ""
    kind: str = ""          # what to collapse on; defaults to the message

    def __post_init__(self) -> None:
        if not self.kind:
            self.kind = self.message


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)

    def add(self, severity: str, where: str, message: str, hint: str = "",
            kind: str = "") -> None:
        self.findings.append(Finding(severity, where, message, hint, kind))

    def count(self, severity: str) -> int:
        return sum(1 for f in self.findings if f.severity == severity)


# --------------------------------------------------------------------------
# reading


def natural_key(text: str) -> list:
    """Sort GigabitEthernet1/0/9 before GigabitEthernet1/0/10, like a human."""
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", text)]


def read_records(path: Path) -> list[dict]:
    """Read a port-assignment CSV, skipping # comment lines.

    Keeps the *real* file line number for each row. A validator that reports a
    line number you cannot navigate to is worse than one that reports none.
    """
    with path.open(newline="") as fh:
        numbered = [(n, ln) for n, ln in enumerate(fh, start=1)
                    if not ln.lstrip().startswith("#")]
    if len(numbered) < 2:
        raise SystemExit(f"{path}: no data rows")

    line_numbers = [n for n, _ in numbered][1:]        # skip the header row
    reader = csv.DictReader([ln for _, ln in numbered])
    rows = []
    for i, row in enumerate(reader):
        clean = {k: (v.strip() if isinstance(v, str) else v) for k, v in row.items()}
        clean["_line"] = line_numbers[i] if i < len(line_numbers) else "?"
        clean["_file"] = path.name
        rows.append(clean)
    return rows


def parse_config(path: Path) -> dict[str, dict]:
    """Parse an IOS running-config into {interface: {description, shutdown, vlan}}.

    Deliberately minimal: this tool cares about which interfaces exist, what
    they are described as, and whether they are administratively down. Anything
    deeper belongs in project 02's compliance engine.
    """
    ifaces: dict[str, dict] = {}
    current = None
    for line in path.read_text(errors="replace").splitlines():
        m = re.match(r"^interface\s+(\S+)", line)
        if m:
            current = m.group(1)
            ifaces[current] = {"description": "", "shutdown": False, "vlan": ""}
            continue
        if current is None:
            continue
        if line and not line.startswith((" ", "\t")):
            current = None
            continue
        body = line.strip()
        if body.startswith("description "):
            ifaces[current]["description"] = body[len("description "):].strip()
        elif body == "shutdown":
            ifaces[current]["shutdown"] = True
        elif body.startswith("switchport access vlan "):
            ifaces[current]["vlan"] = body.rsplit(" ", 1)[-1]
    return ifaces


# --------------------------------------------------------------------------
# checks


def check_format(rows: list[dict], report: Report) -> None:
    for row in rows:
        where = f"{row['_file']}:{row['_line']}"

        for field_name, pattern, hint in (
            ("site", RE_SITE, "3-4 uppercase letters, e.g. PLU"),
            ("space", RE_SPACE, "MDF or IDF<n>, e.g. IDF2"),
            ("rack", RE_RACK, "R + two digits, e.g. R01"),
            ("panel", RE_EQUIP, "two-letter type code + two digits, e.g. PP02"),
            ("panel_port", RE_PORT, "zero-padded, e.g. 09"),
        ):
            value = row.get(field_name, "")
            if not value:
                report.add("error", where, f"{field_name} is empty",
                           kind=f"{field_name} is empty")
            elif not pattern.match(value):
                report.add("error", where, f"{field_name}={value!r}", hint,
                           kind=f"{field_name} does not match the labeling standard")

        outlet = row.get("outlet_id", "")
        if not RE_OUTLET.match(outlet):
            report.add("error", where, f"outlet_id={outlet!r}",
                       "<space>-<panel>-<port>, e.g. IDF2-PP02-14",
                       kind="outlet_id does not match the labeling standard")
        else:
            expected = f"{row.get('space')}-{row.get('panel')}-{row.get('panel_port')}"
            if outlet != expected:
                report.add("error", where,
                           f"{outlet!r}, expected {expected!r}",
                           "this is the string a user reads to you over the phone, "
                           "so it has to be right",
                           kind="outlet_id does not agree with its own row")

        iface = row.get("switch_port", "")
        if iface and not RE_IFACE.match(iface):
            report.add("error", where, f"switch_port={iface!r}",
                       "GigabitEthernet1/0/14, not 'gi1/0/14' or '14' — the short form "
                       "does not survive being pasted into a script",
                       kind="switch_port is not a full interface name")

        role = row.get("role", "")
        if role and role not in VALID_ROLES:
            report.add("error", where, f"role={role!r}",
                       "one of: " + " ".join(sorted(VALID_ROLES)),
                       kind="role is not a defined role")

        status = row.get("status", "")
        if status and status not in VALID_STATUS:
            report.add("error", where, f"status={status!r}",
                       "one of: " + " ".join(sorted(VALID_STATUS)),
                       kind="status is not a defined value")

        media = row.get("media", "")
        if media and media not in VALID_MEDIA:
            report.add("warning", where, f"media={media!r}",
                       "one of: " + " ".join(sorted(VALID_MEDIA)),
                       kind="media is not a recognised type")

        desc = row.get("description", "")
        if desc and not RE_DESCRIPTION.match(desc):
            report.add("error", where, f"{desc!r}",
                       "<ROLE>:<far-end identifier> <free text> — project 03's uplink "
                       "alerting matches on this prefix",
                       kind="description does not follow the labeling standard")
        if desc and role and not desc.startswith(role + ":"):
            report.add("error", where, f"role={role!r} but description is {desc!r}",
                       kind="description prefix disagrees with the role column")

        if not row.get("last_verified"):
            report.add("warning", where, "last_verified is empty",
                       "a record with no date cannot be trusted, because nobody can "
                       "tell whether it predates the change they are investigating")
        elif not re.match(r"^\d{4}-\d{2}-\d{2}$", row["last_verified"]):
            report.add("error", where, f"last_verified={row['last_verified']!r}",
                       "YYYY-MM-DD",
                       kind="last_verified is not an ISO date")


def check_internal(rows: list[dict], report: Report) -> None:
    by_outlet: dict[str, list[dict]] = defaultdict(list)
    by_switchport: dict[tuple[str, str], list[dict]] = defaultdict(list)

    for row in rows:
        by_outlet[row.get("outlet_id", "")].append(row)
        if row.get("switch") and row.get("switch_port"):
            by_switchport[(row["switch"], row["switch_port"])].append(row)

    for outlet, group in by_outlet.items():
        if len(group) > 1:
            lines = ", ".join(f"{r['_file']}:{r['_line']}" for r in group)
            report.add("error", lines, f"duplicate outlet_id {outlet!r}",
                       "two jacks cannot share an identifier; one of these is wrong")

    for (switch, port), group in by_switchport.items():
        if len(group) > 1:
            lines = ", ".join(f"{r['_file']}:{r['_line']}" for r in group)
            report.add("error", lines, f"{switch} {port} is claimed by {len(group)} records",
                       "a switch port serves one outlet")


def check_against_config(rows: list[dict], config: dict[str, dict],
                         device: str, report: Report) -> None:
    """Reconcile records against what the switch actually has configured."""
    recorded = {r["switch_port"]: r for r in rows
                if r.get("switch") == device and r.get("switch_port")}

    for port, row in sorted(recorded.items(), key=lambda kv: natural_key(kv[0])):
        where = f"{row['_file']}:{row['_line']}"
        actual = config.get(port)

        if actual is None:
            report.add("error", where, f"{device} {port}",
                       "a stale record from a hardware change, or a typo. Either way "
                       "someone will patch to it one day and wonder why it is dead",
                       kind="record references an interface the device does not have")
            continue

        expected_desc = row.get("description", "")
        if expected_desc and actual["description"] != expected_desc:
            report.add("error", where,
                       f"{port}: record {expected_desc!r} / device "
                       f"{actual['description']!r}",
                       "the physical layer is the truth. Find out which of these "
                       "describes it, then fix both the record and the device",
                       kind="description drift between the record and the device")

        if row.get("status") == "in-service" and actual["shutdown"]:
            report.add("warning", where, port,
                       "a decommission that finished on one side only",
                       kind="recorded in-service but administratively down")

        if row.get("status") == "spare" and not actual["shutdown"]:
            report.add("info", where, port,
                       "unused ports should be shut; an open live port in a public "
                       "space is an access-control gap, not just untidiness",
                       kind="recorded spare but not shut down")

        want_vlan = row.get("vlan", "")
        if want_vlan and actual["vlan"] and want_vlan != actual["vlan"]:
            report.add("error", where,
                       f"{port}: record {want_vlan}, device {actual['vlan']}",
                       kind="VLAN drift between the record and the device")

    # The other direction: configured ports with nobody claiming them.
    for port, actual in sorted(config.items(), key=lambda kv: natural_key(kv[0])):
        if not re.match(r"^(Gigabit|TenGigabit|FastEthernet)", port):
            continue          # SVIs, port-channels and loopbacks are not patch panel ports
        if port in recorded:
            continue
        if not actual["description"]:
            report.add("warning", f"{device} {port}", "",
                       "the most common audit finding by a wide margin. Trace it, "
                       "identify it, describe it, record it — do not unplug it to "
                       "find out what it is",
                       kind="configured port has no description and no record")
        else:
            report.add("info", f"{device} {port}", actual["description"],
                       "if it is in service it belongs in the record; if it is not, "
                       "it should be shut",
                       kind="configured port has no record")


# --------------------------------------------------------------------------


def print_report(report: Report, quiet: bool) -> None:
    """Collapse repeated findings.

    24 ports with the same stale description is one finding across 24 ports, not
    24 findings. A report nobody reads to the end catches nothing, and the same
    reasoning is why project 02's compliance output collapses too.
    """
    order = {"error": 0, "warning": 1, "info": 2}
    colors = {"error": "\033[31m", "warning": "\033[33m", "info": "\033[36m"}
    reset = "\033[m"

    findings = report.findings
    if quiet:
        findings = [f for f in findings if f.severity == "error"]

    groups: dict[tuple[str, str], list[Finding]] = {}
    for f in findings:
        groups.setdefault((f.severity, f.kind), []).append(f)

    for (severity, kind), group in sorted(
            groups.items(), key=lambda kv: (order[kv[0][0]], kv[0][1])):
        head = group[0]
        count = f"  ({len(group)})" if len(group) > 1 else ""
        print(f"{colors[severity]}{severity.upper():8}{reset}{kind}{count}")
        if len(group) == 1:
            print(f"         {head.where}")
            if head.message != kind:
                print(f"         {head.message}")
        else:
            wheres = [f.where for f in group]
            shown = ", ".join(wheres[:6])
            if len(wheres) > 6:
                shown += f", … (+{len(wheres) - 6} more)"
            print(f"         {shown}")
            if head.message != kind:
                print(f"         e.g. {head.message}")
        if head.hint and not quiet:
            print(f"         \033[2m{head.hint}{reset}")
        print()

    print("=" * 70)
    print(f"{report.count('error')} error(s)  "
          f"{report.count('warning')} warning(s)  "
          f"{report.count('info')} info")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--records", required=True,
                    help="port-assignment CSV, or a glob")
    ap.add_argument("--config", type=Path,
                    help="a collected running-config to reconcile against")
    ap.add_argument("--device",
                    help="device name in the records to reconcile (default: inferred "
                         "from the config filename)")
    ap.add_argument("--fail-on", choices=SEVERITIES, default="error",
                    help="minimum severity that makes this exit non-zero")
    ap.add_argument("--quiet", action="store_true", help="errors only, no hints")
    args = ap.parse_args()

    paths = [Path(p) for p in sorted(glob.glob(args.records))]
    if not paths:
        print(f"no record files matched {args.records!r}", file=sys.stderr)
        return 2

    rows: list[dict] = []
    for path in paths:
        rows.extend(read_records(path))
    print(f"loaded {len(rows)} record(s) from {len(paths)} file(s)\n")

    report = Report()
    check_format(rows, report)
    check_internal(rows, report)

    if args.config:
        if not args.config.exists():
            print(f"config not found: {args.config}", file=sys.stderr)
            return 2
        device = args.device
        if not device:
            # Records name the device; if the config file is a collected archive
            # its stem is the hostname. The mock fixtures are not, so fall back
            # to the single device the records mention.
            named = {r["switch"] for r in rows if r.get("switch")}
            device = args.config.stem if args.config.stem in named else sorted(named)[0]
            print(f"reconciling against device {device!r} "
                  f"(override with --device)\n")
        check_against_config(rows, parse_config(args.config), device, report)

    print_report(report, args.quiet)

    threshold = SEVERITIES.index(args.fail_on)
    worst = max((SEVERITIES.index(f.severity) for f in report.findings), default=-1)
    return 1 if worst >= threshold else 0


if __name__ == "__main__":
    sys.exit(main())
