#!/usr/bin/env python3
"""Audit devices against a declarative compliance policy.

Answers "is the fleet actually configured the way we think it is" — the question
that matters after a deployment, and the one nobody can answer by hand past
about a dozen devices.

Policy lives in rules/compliance.yaml. Each rule is one of:

    must_contain     — every listed line/regex must appear
    must_not_contain — none may appear
    interface        — per-interface assertions, scoped by an interface pattern

    python3 scripts/compliance_check.py -i inventory/lab.yaml --offline
    python3 scripts/compliance_check.py -i inventory/lab.yaml --group access --format json
    python3 scripts/compliance_check.py -i inventory/lab.yaml --fail-on high
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from netlib import (  # noqa: E402
    ConnectionError_,
    Device,
    connect,
    filter_devices,
    get_credentials,
    load_inventory,
)

SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
DEFAULT_POLICY = Path(__file__).resolve().parent.parent / "rules" / "compliance.yaml"


def split_interfaces(config: str) -> dict[str, list[str]]:
    """Split a running-config into {interface_name: [config lines]}."""
    blocks: dict[str, list[str]] = {}
    current = None
    for line in config.splitlines():
        m = re.match(r"^interface\s+(\S+)", line)
        if m:
            current = m.group(1)
            blocks[current] = []
            continue
        if current is not None:
            if line and not line.startswith((" ", "\t")):
                current = None       # dedent ends the block
            else:
                blocks[current].append(line.strip())
    return blocks


def check_line(config: str, expr: str, is_regex: bool) -> bool:
    if is_regex:
        return re.search(expr, config, re.MULTILINE) is not None
    return expr in config


def evaluate(device: Device, config: str, policy: dict) -> list[dict]:
    findings: list[dict] = []
    interfaces = split_interfaces(config)

    for rule in policy.get("rules", []):
        applies_to = rule.get("applies_to", ["all"])
        if "all" not in applies_to and not set(applies_to) & set(device.groups):
            continue

        rtype = rule["type"]
        severity = rule.get("severity", "medium")
        name = rule["name"]
        is_regex = rule.get("regex", False)

        if rtype == "must_contain":
            for expr in rule["lines"]:
                expanded = expand(expr, device)
                if not check_line(config, expanded, is_regex):
                    findings.append({
                        "device": device.name, "rule": name, "severity": severity,
                        "detail": f"missing: {expanded}",
                        "remediation": rule.get("remediation", expanded),
                    })

        elif rtype == "must_not_contain":
            for expr in rule["lines"]:
                expanded = expand(expr, device)
                if check_line(config, expanded, is_regex):
                    findings.append({
                        "device": device.name, "rule": name, "severity": severity,
                        "detail": f"present but forbidden: {expanded}",
                        "remediation": rule.get("remediation", f"no {expanded}"),
                    })

        elif rtype == "interface":
            pattern = re.compile(rule["interface_pattern"])
            exclude = re.compile(rule["exclude_pattern"]) if rule.get("exclude_pattern") else None
            matched_any = False
            for iface, lines in interfaces.items():
                if not pattern.match(iface):
                    continue
                if exclude and exclude.search("\n".join(lines)):
                    continue
                matched_any = True
                body = "\n".join(lines)
                for expr in rule.get("must_contain", []):
                    expanded = expand(expr, device)
                    if not check_line(body, expanded, is_regex):
                        findings.append({
                            "device": device.name, "rule": name, "severity": severity,
                            "detail": f"{iface}: missing '{expanded}'",
                            "remediation": f"interface {iface}\n {expanded}",
                        })
                for expr in rule.get("must_not_contain", []):
                    expanded = expand(expr, device)
                    if check_line(body, expanded, is_regex):
                        findings.append({
                            "device": device.name, "rule": name, "severity": severity,
                            "detail": f"{iface}: forbidden '{expanded}'",
                            "remediation": f"interface {iface}\n no {expanded}",
                        })
            if not matched_any and rule.get("require_match"):
                findings.append({
                    "device": device.name, "rule": name, "severity": severity,
                    "detail": f"no interface matched {rule['interface_pattern']}",
                    "remediation": "verify the interface naming for this platform",
                })

    return findings


def format_findings(findings: list[dict], verbose: bool = False) -> list[str]:
    """Collapse repeated per-interface findings into one line.

    A rule that fails on 24 edge ports is one problem with one fix, not 24
    findings to read. Printing it 24 times buries the other rules that failed,
    which is exactly when someone stops reading the report.
    """
    out: list[str] = []
    grouped: dict[tuple, list[dict]] = {}
    for f in findings:
        grouped.setdefault((f["severity"], f["rule"]), []).append(f)

    for (severity, rule), items in sorted(
        grouped.items(), key=lambda kv: -SEVERITY_ORDER[kv[0][0]]
    ):
        out.append(f"{severity.upper():<8} {rule}  ({len(items)})" if len(items) > 1
                   else f"{severity.upper():<8} {rule}")

        if verbose or len(items) <= 3:
            for item in items:
                out.append(f"         {item['detail']}")
            continue

        # Group the collapsed details by the shared part of the message so
        # "Gi1/0/1: missing X" through "Gi1/0/24: missing X" becomes one line.
        by_suffix: dict[str, list[str]] = {}
        for item in items:
            iface, _, rest = item["detail"].partition(": ")
            if rest:
                by_suffix.setdefault(rest, []).append(iface)
            else:
                by_suffix.setdefault(item["detail"], []).append("")
        for suffix, ifaces in by_suffix.items():
            scope = summarize_interfaces([i for i in ifaces if i])
            out.append(f"         {suffix}" + (f"  on {scope}" if scope else ""))
    return out


def summarize_interfaces(names: list[str]) -> str:
    """['Gi1/0/1'..'Gi1/0/24'] -> 'GigabitEthernet1/0/1-24 (24 ports)'."""
    if not names:
        return ""
    if len(names) == 1:
        return names[0]

    parsed = []
    for n in names:
        m = re.match(r"^(.*?)(\d+)$", n)
        if not m:
            return f"{len(names)} interfaces"
        parsed.append((m.group(1), int(m.group(2))))

    prefixes = {p for p, _ in parsed}
    if len(prefixes) != 1:
        return f"{len(names)} interfaces"
    prefix = prefixes.pop()

    nums = sorted(n for _, n in parsed)
    ranges, start, prev = [], nums[0], nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
            continue
        ranges.append((start, prev))
        start = prev = n
    ranges.append((start, prev))

    spans = ",".join(f"{a}" if a == b else f"{a}-{b}" for a, b in ranges)
    return f"{prefix}{spans} ({len(nums)} ports)"


def expand(expr: str, device: Device) -> str:
    """Substitute {{var}} from the device's inventory vars into a rule."""
    def sub(m):
        return str(device.vars.get(m.group(1), m.group(0)))
    return re.sub(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}", sub, expr)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-i", "--inventory", required=True)
    ap.add_argument("-p", "--policy", default=str(DEFAULT_POLICY))
    ap.add_argument("--group")
    ap.add_argument("--pattern")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--format", choices=["text", "json", "csv"], default="text")
    ap.add_argument("--fail-on", choices=list(SEVERITY_ORDER), default="high",
                    help="exit non-zero if any finding is at or above this severity")
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="list every affected interface instead of collapsing ranges")
    ap.add_argument("--remediate-script", metavar="PATH",
                    help="write the fix-it config lines to a file for review")
    args = ap.parse_args(argv)

    policy = yaml.safe_load(Path(args.policy).read_text(encoding="utf-8"))
    devices = filter_devices(load_inventory(args.inventory), args.group, args.pattern)
    if not devices:
        print("error: no devices matched", file=sys.stderr)
        return 1

    creds = {} if args.offline else get_credentials()
    all_findings: list[dict] = []
    unreachable: list[str] = []

    for device in devices:
        try:
            with connect(device, offline=args.offline, creds=creds) as conn:
                config = conn.send_command("show running-config")
        except (ConnectionError_, Exception) as exc:  # noqa: BLE001
            unreachable.append(f"{device.name}: {exc}")
            continue
        all_findings.extend(evaluate(device, config, policy))

    # --- output --------------------------------------------------------
    if args.format == "json":
        print(json.dumps(
            {"findings": all_findings, "unreachable": unreachable,
             "devices_checked": len(devices) - len(unreachable)},
            indent=2,
        ))
    elif args.format == "csv":
        import csv as _csv
        writer = _csv.writer(sys.stdout)
        writer.writerow(["device", "severity", "rule", "detail"])
        for f in all_findings:
            writer.writerow([f["device"], f["severity"], f["rule"], f["detail"]])
    else:
        print(f"Compliance audit — {policy.get('name', 'policy')}")
        print(f"Devices checked: {len(devices) - len(unreachable)}/{len(devices)}")
        print("=" * 70)
        by_device: dict[str, list[dict]] = {}
        for f in all_findings:
            by_device.setdefault(f["device"], []).append(f)

        for device in devices:
            if device.name in [u.split(":")[0] for u in unreachable]:
                continue
            findings = by_device.get(device.name, [])
            if not findings:
                print(f"\n  [PASS]  {device.name} — fully compliant")
                continue
            print(f"\n  [FAIL]  {device.name} — {len(findings)} finding(s)")
            for line in format_findings(findings, verbose=args.verbose):
                print(f"          {line}")

        if unreachable:
            print(f"\n  UNREACHABLE ({len(unreachable)}):")
            for u in unreachable:
                print(f"          {u}")

        counts = {s: sum(1 for f in all_findings if f["severity"] == s) for s in SEVERITY_ORDER}
        print("\n" + "=" * 70)
        print("  ".join(f"{s}: {n}" for s, n in counts.items() if n) or "No findings.")

    if args.remediate_script and all_findings:
        lines = ["! Remediation generated by compliance_check.py",
                 "! REVIEW BEFORE APPLYING. Not every finding should be auto-fixed.", ""]
        by_device2: dict[str, list[str]] = {}
        for f in all_findings:
            by_device2.setdefault(f["device"], []).append(f["remediation"])
        for dev, fixes in by_device2.items():
            lines += [f"! ---- {dev} ----"] + fixes + [""]
        Path(args.remediate_script).write_text("\n".join(lines), encoding="utf-8")
        print(f"\nRemediation written to {args.remediate_script}")

    threshold = SEVERITY_ORDER[args.fail_on]
    blocking = [f for f in all_findings if SEVERITY_ORDER[f["severity"]] >= threshold]
    if blocking or unreachable:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
